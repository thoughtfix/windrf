// Wingman: WindRF's data-only firmware for ESP32 boards, here the ESP32-C5. Part of WindRF (thoughtfix, GPL-3.0).
//
// Headless. Hears Wi-Fi (2.4 and 5 GHz) and Bluetooth LE, and reports it to the host over USB.
// It notices: a network is new, a network changed, deauths are flying. The host judges:
// signatures and alerts live there, so they can change without flashing.
//
// With nobody reading, records wait in memory, the oldest making room for the newest.
//
// Listens only, unless the host sends "scan active". Then BLE scans ask devices for their scan
// response and Wi-Fi scans send probe requests, both from random addresses made at each start.
// Nothing is ever advertised or connected to.
//
// Wire format: wingman/protocol.md
#include <stdarg.h>
#include <stdatomic.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "driver/gpio.h"
#include "driver/usb_serial_jtag.h"
#include "esp_event.h"
#include "esp_log.h"
#include "esp_netif.h"
#include "esp_psram.h"
#include "esp_random.h"
#include "esp_system.h"
#include "esp_task_wdt.h"
#include "esp_timer.h"
#include "esp_wifi.h"
#include "freertos/FreeRTOS.h"
#include "freertos/idf_additions.h"
#include "freertos/ringbuf.h"
#include "freertos/semphr.h"
#include "freertos/task.h"
#include "host/ble_hs.h"
#include "host/util/util.h"
#include "nimble/nimble_port.h"
#include "nimble/nimble_port_freertos.h"
#include "nvs_flash.h"

#define FW_VERSION "0.6"
#define PROTO_VERSION 2
#define ANTENNA_GPIO GPIO_NUM_26   // Waveshare ESP32-C5-Zero only: low = onboard, high = IPEX connector
#define RING_BYTES (48 * 1024)
#define RING_BYTES_PSRAM (2 * 1024 * 1024)
#define FRAME_MAX 512          // longest frame forwarded
#define DWELL_MS 300
#define GUARD_MS 500           // on the guarded channel, between
#define GUARD_HOP_MS 250       // short looks at the others
#define LIST_EVERY_MS 30000
#define AP_MAX 128
#define AP_FORGET_MS 90000
#define NEWS_PER_S 20          // new or changed networks told at once. The rest wait for the list
#define BLE_ROUND_MS 30000
#define BLE_REPEAT_MS 1000     // the same advertisement is reported once in this long
#define BLE_REPEAT_IDLE_MS 30000   // and in this long while nobody reads, so memory lasts

static const char HEX[] = "0123456789abcdef";

// Told apart by the extra memory: the XIAO has it, the Waveshare does not.
static bool xiao;

static int64_t now_ms(void) { return esp_timer_get_time() / 1000; }

// ---------------------------------------------------------------- records to the host

// Radio callbacks only copy into the ring. One task formats and writes.
typedef struct {
    char type;              // B, A, N, M or C
    uint32_t at;            // ms since start
    int8_t rssi;
    uint8_t ch, a, b;       // meaning depends on type, see wingman/protocol.md
    uint8_t mac[6];
    uint16_t len;
    uint8_t data[];
} rec_t;

static RingbufHandle_t ring;
static atomic_uint dropped;
static volatile bool stalled;   // nobody is reading
static SemaphoreHandle_t out_mux;

static void emit(char type, const uint8_t mac[6], uint8_t ch, int8_t rssi, uint8_t a, uint8_t b,
                 const uint8_t *data, uint16_t len)
{
    rec_t *r;
    for (int tries = 0; xRingbufferSendAcquire(ring, (void **)&r, sizeof(rec_t) + len, 0) != pdTRUE; tries++) {
        size_t sz;
        void *oldest = tries < 8 ? xRingbufferReceive(ring, &sz, 0) : NULL;
        atomic_fetch_add(&dropped, 1);
        if (!oldest) return;
        vRingbufferReturnItem(ring, oldest);
    }
    r->type = type;
    r->at = (uint32_t)now_ms();
    r->rssi = rssi;
    r->ch = ch;
    r->a = a;
    r->b = b;
    memcpy(r->mac, mac, 6);
    r->len = len;
    if (len) memcpy(r->data, data, len);
    xRingbufferSendComplete(ring, r);
}

// Adds the checksum and sends. buf needs 5 spare bytes after n. With wait, blocks until it is gone.
static void send_line(char *buf, int n, bool wait)
{
    uint8_t x = 0;
    for (int i = 1; i < n; i++) x ^= (uint8_t)buf[i];
    buf[n++] = '*';
    buf[n++] = HEX[x >> 4];
    buf[n++] = HEX[x & 15];
    buf[n++] = '\n';
    for (int64_t t0 = now_ms();;) {
        bool sent = false;
        if (usb_serial_jtag_is_connected()) {
            xSemaphoreTake(out_mux, portMAX_DELAY);
            sent = usb_serial_jtag_write_bytes(buf, n, pdMS_TO_TICKS(50)) == n;
            xSemaphoreGive(out_mux);
        }
        if (sent) {
            if (wait) stalled = false;
            return;
        }
        if (!wait) return;
        if (now_ms() - t0 > 2000) stalled = true;
        vTaskDelay(pdMS_TO_TICKS(50));
    }
}

static void sendf(const char *fmt, ...) __attribute__((format(printf, 1, 2)));
static void sendf(const char *fmt, ...)
{
    char buf[160];
    va_list ap;
    va_start(ap, fmt);
    int n = vsnprintf(buf, sizeof(buf) - 5, fmt, ap);
    va_end(ap);
    if (n > (int)sizeof(buf) - 6) n = sizeof(buf) - 6;
    send_line(buf, n, false);
}

static void writer_task(void *arg)
{
    static char line[FRAME_MAX * 2 + 80];
    uint32_t told_age = 0;
    for (;;) {
        size_t sz;
        rec_t *r = xRingbufferReceive(ring, &sz, portMAX_DELAY);
        if (!r) continue;
        const uint32_t at = r->at;
        int n;
        if (r->type == 'C') {
            const uint16_t *v = (const uint16_t *)r->data;
            n = snprintf(line, sizeof(line), "$C,%u,%u,%u,%u,%u", r->ch, v[0], v[1], v[2], v[3]);
        } else {
            n = snprintf(line, sizeof(line), "$%c,%02x%02x%02x%02x%02x%02x,%u,%d,%u,%u,", r->type,
                         r->mac[0], r->mac[1], r->mac[2], r->mac[3], r->mac[4], r->mac[5],
                         r->ch, r->rssi, r->a, r->b);
            for (int i = 0; i < r->len; i++) {
                line[n++] = HEX[r->data[i] >> 4];
                line[n++] = HEX[r->data[i] & 15];
            }
        }
        vRingbufferReturnItem(ring, r);   // before sending: emit() may need the room
        uint32_t age = ((uint32_t)now_ms() - at) / 1000;
        if (age < 2) age = 0;
        if (age != told_age) {
            char late[40];
            send_line(late, snprintf(late, sizeof(late) - 5, "$L,%lu,%u", (unsigned long)age, atomic_load(&dropped)), true);
            told_age = age;
        }
        send_line(line, n, true);
    }
}

static void send_hello(void)
{
    static const char *const WHY[] = {"unknown", "power", "pin", "software", "crash", "stuck", "stuck", "stuck"};
    int why = esp_reset_reason();
    sendf("$H,wingman,%s,%d,%s,%s,%s", FW_VERSION, PROTO_VERSION, esp_get_idf_version(),
          why == ESP_RST_BROWNOUT ? "low voltage" : why == ESP_RST_USB ? "usb" : why < 8 ? WHY[why] : "unknown",
          xiao ? "xiao" : "waveshare");
}

// ---------------------------------------------------------------- settings from the host

static volatile bool paused;
static volatile wifi_band_mode_t band = WIFI_BAND_MODE_AUTO;
static volatile bool antenna_ext;
static volatile bool active;      // transmits scan and probe requests
static volatile uint8_t guard;    // channel to stay on most of the time, 0 = none
static volatile bool want_list;

static void set_antenna(bool ext)
{
    if (!xiao) gpio_set_level(ANTENNA_GPIO, ext);
    antenna_ext = ext || xiao;      // the XIAO only has the connector
}

static const char *band_name(void)
{
    return band == WIFI_BAND_MODE_2G_ONLY ? "2" : band == WIFI_BAND_MODE_5G_ONLY ? "5" : "all";
}

// ---------------------------------------------------------------- Bluetooth LE

static SemaphoreHandle_t ble_ready, ble_done;
static volatile bool ble_on;

// The controller's own duplicate filter reports each address once and never again, so a tracker
// would look like it had left. This one lets every advertisement through again after a second.
static bool ble_due(const struct ble_gap_disc_desc *d)
{
    static struct { uint32_t hash, at; } slots[256];
    uint32_t h = 2166136261u;
    for (int i = 0; i < 6; i++) h = (h ^ d->addr.val[i]) * 16777619u;
    h = (h ^ d->event_type) * 16777619u;
    for (int i = 0; i < d->length_data; i++) h = (h ^ d->data[i]) * 16777619u;
    uint32_t t = (uint32_t)now_ms();
    int i = (h ^ (h >> 16)) & 255;
    if (slots[i].hash == h && t - slots[i].at < (stalled ? BLE_REPEAT_IDLE_MS : BLE_REPEAT_MS)) return false;
    slots[i].hash = h;
    slots[i].at = t;
    return true;
}

static int on_gap(struct ble_gap_event *e, void *arg)
{
    if (e->type == BLE_GAP_EVENT_DISC) {
        if (!ble_due(&e->disc)) return 0;
        uint8_t mac[6];
        for (int i = 0; i < 6; i++) mac[i] = e->disc.addr.val[5 - i];
        emit('B', mac, 0, e->disc.rssi, e->disc.addr.type, e->disc.event_type, e->disc.data, e->disc.length_data);
    } else if (e->type == BLE_GAP_EVENT_DISC_COMPLETE) {
        xSemaphoreGive(ble_done);
    }
    return 0;
}

static void on_sync(void) { xSemaphoreGive(ble_ready); }
static void ble_host_task(void *arg)
{
    nimble_port_run();
    nimble_port_freertos_deinit();
}

static void ble_task(void *arg)
{
    xSemaphoreTake(ble_ready, portMAX_DELAY);
    // A random address, so active scans do not give away the chip's own.
    ble_addr_t rnd;
    int rc = ble_hs_id_gen_rnd(1, &rnd);
    if (!rc) rc = ble_hs_id_set_rnd(rnd.val);
    if (rc) sendf("$E,ble address,%d", rc);
    ESP_ERROR_CHECK(esp_task_wdt_add(NULL));
    int failed = 0;
    for (;;) {
        esp_task_wdt_reset();
        if (paused) {
            ble_on = false;
            vTaskDelay(pdMS_TO_TICKS(100));
            continue;
        }
        // Half the airtime (50 of every 100 ms): Wi-Fi shares this radio.
        const bool asking = active;
        const struct ble_gap_disc_params p = {.passive = !asking, .itvl = 160, .window = 80};
        xSemaphoreTake(ble_done, 0);
        rc = ble_gap_disc(BLE_OWN_ADDR_RANDOM, BLE_HS_FOREVER, &p, on_gap, NULL);
        ble_on = rc == 0;
        if (rc) {
            sendf("$E,ble scan,%d", rc);
            if (++failed >= 10) esp_restart();
            vTaskDelay(pdMS_TO_TICKS(2000));
            continue;
        }
        failed = 0;
        // Started afresh now and then, by our own clock: the host stack's timer does not end a scan here.
        bool ended = false;
        for (int64_t t0 = now_ms(); !ended && !paused && asking == active && now_ms() - t0 < BLE_ROUND_MS;) {
            esp_task_wdt_reset();
            ended = xSemaphoreTake(ble_done, pdMS_TO_TICKS(200)) == pdTRUE;
        }
        if (!ended && (rc = ble_gap_disc_cancel()) && rc != BLE_HS_EALREADY) sendf("$E,ble stop,%d", rc);
    }
}

// ---------------------------------------------------------------- networks

static volatile uint8_t cur_ch;

typedef struct {
    bool used;
    uint8_t bssid[6], ch, auth, ssid_len;
    int8_t rssi;
    uint8_t ssid[32];
    uint32_t seen, told;
} ap_t;

static ap_t aps[AP_MAX];
static portMUX_TYPE ap_mux = portMUX_INITIALIZER_UNLOCKED;

// Reads name, channel and security from a beacon or probe response.
static bool read_beacon(const uint8_t *f, int len, ap_t *ap)
{
    if (len < 36) return false;
    bool rsn = false, wpa = false, psk = false, sae = false, ent = false, owe = false, ds = false;
    for (int i = 36; i + 2 <= len;) {
        const uint8_t id = f[i], l = f[i + 1], *v = f + i + 2;
        if (i + 2 + l > len) break;
        if (id == 0 && l <= 32) {
            bool hidden = true;
            for (int k = 0; k < l; k++) if (v[k]) hidden = false;
            ap->ssid_len = hidden ? 0 : l;
            memcpy(ap->ssid, v, ap->ssid_len);
        } else if (id == 3 && l == 1) {
            ap->ch = v[0];
            ds = true;
        } else if (id == 61 && l && !ds) {
            ap->ch = v[0];
        } else if (id == 48 && l >= 8) {
            rsn = true;
            int at = 8 + 4 * (v[6] | v[7] << 8);          // past the pairwise ciphers
            int n = at + 2 <= l ? v[at] | v[at + 1] << 8 : 0;
            for (at += 2; n-- > 0 && at + 4 <= l; at += 4) {
                if (memcmp(v + at, "\x00\x0f\xac", 3)) continue;
                switch (v[at + 3]) {
                case 2: case 4: case 6: psk = true; break;
                case 8: case 9: case 24: case 25: sae = true; break;
                case 18: owe = true; break;
                default: ent = true;
                }
            }
        } else if (id == 221 && l >= 4 && !memcmp(v, "\x00\x50\xf2\x01", 4)) {
            wpa = true;
        }
        i += 2 + l;
    }
    if (rsn)
        ap->auth = owe ? WIFI_AUTH_OWE : sae && psk ? WIFI_AUTH_WPA2_WPA3_PSK : sae ? WIFI_AUTH_WPA3_PSK
                 : ent && !psk ? WIFI_AUTH_WPA2_ENTERPRISE : wpa ? WIFI_AUTH_WPA_WPA2_PSK : WIFI_AUTH_WPA2_PSK;
    else
        ap->auth = wpa ? WIFI_AUTH_WPA_PSK : f[34] & 0x10 ? WIFI_AUTH_WEP : WIFI_AUTH_OPEN;
    return true;
}

static void tell(const ap_t *ap, uint8_t why)
{
    emit('A', ap->bssid, ap->ch, ap->rssi, ap->auth, why, ap->ssid, ap->ssid_len);
}

// Keeps the list of networks, and tells the host at once when one is new or different.
static void note_network(const uint8_t *f, int len, int8_t rssi)
{
    static uint32_t second;
    static int told;
    ap_t now = {.ch = cur_ch, .rssi = rssi};
    if (!read_beacon(f, len, &now)) return;
    memcpy(now.bssid, f + 16, 6);
    const uint32_t t = (uint32_t)now_ms();
    if (t / 1000 != second) {
        second = t / 1000;
        told = 0;
    }
    uint8_t why = 0;
    portENTER_CRITICAL(&ap_mux);
    ap_t *hit = NULL, *spare = &aps[0];
    for (int i = 0; i < AP_MAX && !hit; i++) {
        ap_t *a = &aps[i];
        if (a->used && !memcmp(a->bssid, now.bssid, 6)) hit = a;
        else if (spare->used && (!a->used || t - a->seen > t - spare->seen)) spare = a;
    }
    if (!hit) {
        now.used = true;
        now.seen = now.told = t;
        *spare = now;
        why = 1;
    } else {
        if (!now.ssid_len) {              // a hidden network keeps the name it once gave
            now.ssid_len = hit->ssid_len;
            memcpy(now.ssid, hit->ssid, sizeof(now.ssid));
        }
        hit->seen = t;
        hit->rssi = now.rssi = (3 * hit->rssi + rssi) / 4;
        bool differs = now.auth != hit->auth || now.ch != hit->ch || now.ssid_len != hit->ssid_len ||
                       memcmp(now.ssid, hit->ssid, now.ssid_len);
        if (differs && t - hit->told >= 1000) {
            now.used = true;
            now.seen = now.told = t;
            *hit = now;
            why = 2;
        }
    }
    portEXIT_CRITICAL(&ap_mux);
    if (why && told++ < NEWS_PER_S) tell(&now, why);
}

// ---------------------------------------------------------------- Wi-Fi listener

static atomic_uint n_frames, n_deauth, n_disassoc;
static volatile uint32_t last_rid, last_pwn;
static const uint8_t PWN_ADDR[6] = {0xDE, 0xAD, 0xBE, 0xEF, 0xDE, 0xAD};
static const uint8_t RID_VENDOR[4] = {0xFA, 0x0B, 0xBC, 0x0D};               // in beacons
static const uint8_t RID_NAN[6] = {0x88, 0x69, 0x19, 0x9D, 0x92, 0x09};      // in NAN action frames

static bool has_rid_element(const uint8_t *f, int len)
{
    for (int i = 36; i + 2 <= len;) {
        int l = f[i + 1];
        if (i + 2 + l > len) break;
        if (f[i] == 221 && l >= 4 && !memcmp(f + i + 2, RID_VENDOR, 4)) return true;
        i += 2 + l;
    }
    return false;
}

// At most one forwarded frame a second of each interesting kind.
static bool due(volatile uint32_t *last)
{
    uint32_t t = (uint32_t)now_ms();
    if (*last && t - *last < 1000) return false;
    *last = t;
    return true;
}

static void on_frame(void *buf, wifi_promiscuous_pkt_type_t type)
{
    atomic_fetch_add(&n_frames, 1);
    if (type != WIFI_PKT_MGMT) return;
    const wifi_promiscuous_pkt_t *p = buf;
    const uint8_t *f = p->payload;
    int len = (int)p->rx_ctrl.sig_len - 4;   // without the FCS
    if (len < 24 || (f[0] & 0x0C)) return;
    uint8_t sub = f[0] >> 4;
    if (sub == 8 || sub == 5) note_network(f, len, p->rx_ctrl.rssi);
    bool want = false;
    if (sub == 12 || sub == 10) {
        // Count every one, forward the first few of each visit.
        unsigned seen = atomic_fetch_add(sub == 12 ? &n_deauth : &n_disassoc, 1);
        want = seen < 8;
    } else if (sub == 8) {
        if (len > 36 && (!memcmp(f + 10, PWN_ADDR, 6) || memmem(f + 36, len - 36, "pwnd_tot", 8))) want = due(&last_pwn);
        else if (has_rid_element(f, len)) want = due(&last_rid);
    } else if (sub == 13) {
        if (memmem(f + 24, len - 24, RID_NAN, 6)) want = due(&last_rid);
    }
    if (want) emit('M', f + 10, cur_ch, p->rx_ctrl.rssi, sub, 0, f, len > FRAME_MAX ? FRAME_MAX : len);
}

// ---------------------------------------------------------------- channel plan

static const uint8_t CH24[] = {1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11};
static const uint8_t CH5[] = {36, 40, 44, 48, 52, 56, 60, 64, 100, 104, 108, 112, 116, 120, 124,
                              128, 132, 136, 140, 144, 149, 153, 157, 161, 165};
static bool refused[256];
static uint8_t busy_ch[8];      // channels with the most access points, best first
static int busy_n;

// Asks networks on this channel to answer. Never on the radar channels (52 to 144).
static void send_probe(uint8_t ch)
{
    if (ch >= 52 && ch <= 144) return;
    uint8_t p[] = {0x40, 0, 0, 0, 255, 255, 255, 255, 255, 255, 0, 0, 0, 0, 0, 0, 255, 255, 255, 255, 255, 255, 0, 0,
                   0, 0, 1, 8, 0x8C, 0x12, 0x98, 0x24, 0xB0, 0x48, 0x60, 0x6C};
    esp_wifi_get_mac(WIFI_IF_STA, p + 10);
    esp_err_t err = esp_wifi_80211_tx(WIFI_IF_STA, p, sizeof(p), true);
    static bool told;
    if (err != ESP_OK && !told) {
        told = true;
        sendf("$E,probe,%d", err);
    }
}

// Listens on one channel, then reports how busy it was.
static void visit(uint8_t ch, int ms)
{
    esp_task_wdt_reset();
    if (refused[ch]) {
        vTaskDelay(1);
        return;
    }
    esp_err_t err = esp_wifi_set_channel(ch, WIFI_SECOND_CHAN_NONE);
    if (err != ESP_OK) {
        refused[ch] = true;
        sendf("$E,channel %u,%d", ch, err);
        return;
    }
    cur_ch = ch;
    atomic_store(&n_frames, 0);
    atomic_store(&n_deauth, 0);
    atomic_store(&n_disassoc, 0);
    int64_t t0 = now_ms();
    if (active) send_probe(ch);
    vTaskDelay(pdMS_TO_TICKS(ms));
    const uint16_t v[4] = {now_ms() - t0, atomic_load(&n_frames), atomic_load(&n_deauth), atomic_load(&n_disassoc)};
    static const uint8_t none[6];
    if (!stalled || v[2] || v[3]) emit('C', none, ch, 0, 0, 0, (const uint8_t *)v, sizeof(v));
}

// Every network around, then N. Also works out which channels deserve more time.
static void send_list(void)
{
    int per_ch[256] = {0}, sent = 0;
    for (int i = 0; i < AP_MAX; i++) {
        portENTER_CRITICAL(&ap_mux);
        if (aps[i].used && (uint32_t)now_ms() - aps[i].seen > AP_FORGET_MS) aps[i].used = false;
        ap_t ap = aps[i];
        portEXIT_CRITICAL(&ap_mux);
        if (!ap.used) continue;
        if (ap.ch > 14 ? band != WIFI_BAND_MODE_2G_ONLY : band != WIFI_BAND_MODE_5G_ONLY) per_ch[ap.ch]++;
        tell(&ap, 0);
        sent++;
    }
    busy_n = 0;
    while (busy_n < (int)sizeof(busy_ch)) {
        int best = 0;
        for (int c = 1; c < 256; c++) if (per_ch[c] > per_ch[best]) best = c;
        if (!best) break;
        busy_ch[busy_n++] = best;
        per_ch[best] = 0;
    }
    static const uint8_t none[6];
    emit('N', none, 0, 0, sent, 0, NULL, 0);
}

static void wifi_task(void *arg)
{
    wifi_band_mode_t applied = WIFI_BAND_MODE_AUTO;
    int sweep = 0, again = 0;
    bool on = false;
    int64_t listed = now_ms() - LIST_EVERY_MS + 8000;      // the first list after one sweep
    ESP_ERROR_CHECK(esp_task_wdt_add(NULL));
    for (;;) {
        esp_task_wdt_reset();
        if (paused) {
            if (on) esp_wifi_set_promiscuous(on = false);
            vTaskDelay(pdMS_TO_TICKS(100));
            continue;
        }
        if (applied != band) {
            wifi_band_mode_t want = band;
            esp_wifi_set_promiscuous(on = false);
            esp_err_t err = esp_wifi_set_band_mode(want);
            if (err != ESP_OK) sendf("$E,band,%d", err);
            applied = want;
            memset(refused, 0, sizeof(refused));
            sweep = busy_n = 0;
        }
        if (!on) esp_wifi_set_promiscuous(on = true);
        const int n24 = applied == WIFI_BAND_MODE_5G_ONLY ? 0 : sizeof(CH24);
        const int n5 = applied == WIFI_BAND_MODE_2G_ONLY ? 0 : sizeof(CH5);
        const uint8_t home = guard;
        const bool guarding = home && !refused[home] && (home > 14 ? n5 : n24);
        // Guarding: two thirds of the time at home, short looks elsewhere. Otherwise sweep every
        // channel, and go back on every third visit to one with access points on it.
        if (guarding) visit(home, GUARD_MS);
        for (int k = 0; k < (guarding ? 1 : 2); k++) {
            int i = sweep++ % (n24 + n5);
            uint8_t ch = i < n24 ? CH24[i] : CH5[i - n24];
            if (!guarding || ch != home) visit(ch, guarding ? GUARD_HOP_MS : DWELL_MS);
        }
        if (!guarding && busy_n) visit(busy_ch[again++ % busy_n], DWELL_MS);
        if (want_list || now_ms() - listed >= LIST_EVERY_MS) {
            want_list = false;
            listed = now_ms();
            send_list();
        }
    }
}

// ---------------------------------------------------------------- host commands

// Drops what is waiting and the networks known so far: a fresh start for the host.
static void forget(void)
{
    size_t sz;
    for (void *r; (r = xRingbufferReceive(ring, &sz, 0));) vRingbufferReturnItem(ring, r);
    portENTER_CRITICAL(&ap_mux);
    for (int i = 0; i < AP_MAX; i++) aps[i].used = false;
    portEXIT_CRITICAL(&ap_mux);
}

static void command(char *s)
{
    if (!strcmp(s, "hello")) send_hello();
    else if (!strcmp(s, "pause")) paused = true;
    else if (!strcmp(s, "resume")) paused = false;
    else if (!strcmp(s, "band 2")) band = WIFI_BAND_MODE_2G_ONLY;
    else if (!strcmp(s, "band 5")) band = WIFI_BAND_MODE_5G_ONLY;
    else if (!strcmp(s, "band all")) band = WIFI_BAND_MODE_AUTO;
    else if (!strcmp(s, "list")) want_list = true;
    else if (!strcmp(s, "clear")) forget();
    else if (!strcmp(s, "guard off")) guard = 0;
    else if (!strncmp(s, "guard ", 6) && atoi(s + 6) > 0 && atoi(s + 6) < 178) guard = atoi(s + 6);
    else if (!strcmp(s, "scan passive")) active = false;
    else if (!strcmp(s, "scan active")) active = true;
    else if (!strcmp(s, "antenna int")) set_antenna(false);
    else if (!strcmp(s, "antenna ext")) set_antenna(true);
    else return;   // ModemManager and friends probe serial ports: stay quiet
    sendf("$K,%s", s);
}

static void command_task(void *arg)
{
    char line[64];
    int n = 0;
    int64_t next = 0;
    for (;;) {
        uint8_t c;
        if (usb_serial_jtag_read_bytes(&c, 1, pdMS_TO_TICKS(200)) == 1) {
            if (c == '\n' || c == '\r') {
                line[n] = 0;
                if (n) command(line);
                n = 0;
            } else if (n < (int)sizeof(line) - 1) {
                line[n++] = c;
            }
        }
        if (now_ms() >= next) {
            next = now_ms() + 5000;
            sendf("$S,%lld,%lu,%lu,%u,%d,%d,%s,%s,%s,%u", now_ms() / 1000, (unsigned long)esp_get_free_heap_size(),
                  (unsigned long)esp_get_minimum_free_heap_size(), atomic_load(&dropped), ble_on, paused, band_name(),
                  antenna_ext ? "ext" : "int", active ? "active" : "passive", guard);
        }
    }
}

// ---------------------------------------------------------------- start

void app_main(void)
{
    esp_log_level_set("*", ESP_LOG_ERROR);
    usb_serial_jtag_driver_config_t usb = {.tx_buffer_size = 8192, .rx_buffer_size = 512};
    ESP_ERROR_CHECK(usb_serial_jtag_driver_install(&usb));
    xiao = esp_psram_is_initialized();
    if (!xiao) ESP_ERROR_CHECK(gpio_set_direction(ANTENNA_GPIO, GPIO_MODE_OUTPUT));
    set_antenna(false);
    out_mux = xSemaphoreCreateMutex();
    ble_ready = xSemaphoreCreateBinary();
    ble_done = xSemaphoreCreateBinary();
    ring = xiao ? xRingbufferCreateWithCaps(RING_BYTES_PSRAM, RINGBUF_TYPE_NOSPLIT, MALLOC_CAP_SPIRAM)
                : xRingbufferCreate(RING_BYTES, RINGBUF_TYPE_NOSPLIT);
    configASSERT(out_mux && ble_ready && ble_done && ring);

    esp_err_t err = nvs_flash_init();
    if (err == ESP_ERR_NVS_NO_FREE_PAGES || err == ESP_ERR_NVS_NEW_VERSION_FOUND) {
        ESP_ERROR_CHECK(nvs_flash_erase());
        err = nvs_flash_init();
    }
    ESP_ERROR_CHECK(err);
    ESP_ERROR_CHECK(esp_netif_init());
    ESP_ERROR_CHECK(esp_event_loop_create_default());

    xTaskCreate(writer_task, "writer", 4096, NULL, 6, NULL);
    xTaskCreate(command_task, "command", 4096, NULL, 5, NULL);
    send_hello();

    wifi_init_config_t init = WIFI_INIT_CONFIG_DEFAULT();
    ESP_ERROR_CHECK(esp_wifi_init(&init));
    ESP_ERROR_CHECK(esp_wifi_set_storage(WIFI_STORAGE_RAM));
    ESP_ERROR_CHECK(esp_wifi_set_mode(WIFI_MODE_STA));
    uint8_t mac[6];
    esp_fill_random(mac, sizeof(mac));
    mac[0] = (mac[0] & 0xFC) | 2;      // locally administered, one device
    ESP_ERROR_CHECK(esp_wifi_set_mac(WIFI_IF_STA, mac));
    ESP_ERROR_CHECK(esp_wifi_start());
    ESP_ERROR_CHECK(esp_wifi_set_band_mode(WIFI_BAND_MODE_AUTO));
    const wifi_promiscuous_filter_t filt = {.filter_mask = WIFI_PROMIS_FILTER_MASK_MGMT | WIFI_PROMIS_FILTER_MASK_DATA};
    ESP_ERROR_CHECK(esp_wifi_set_promiscuous_filter(&filt));
    ESP_ERROR_CHECK(esp_wifi_set_promiscuous_rx_cb(on_frame));

    ESP_ERROR_CHECK(nimble_port_init());
    ble_hs_cfg.sync_cb = on_sync;
    nimble_port_freertos_init(ble_host_task);

    xTaskCreate(ble_task, "ble", 4096, NULL, 4, NULL);
    xTaskCreate(wifi_task, "wifi_scan", 6144, NULL, 4, NULL);
}
