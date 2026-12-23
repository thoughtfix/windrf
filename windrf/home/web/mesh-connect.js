// Put into Meshtastic's own page by windrf-home. Its node is the one that serves the page, so it connects to that by
// itself instead of waiting on an empty dashboard. Only in English, and only once per load: after that it is theirs.
(() => {
  const button = (where, text) => [...where.querySelectorAll("button, [role=tab]")].find(b => b.textContent.trim() === text);
  let step = 0, tries = 0;
  const timer = setInterval(() => {
    if (++tries > 240) return clearInterval(timer);                  // a minute
    const dialog = document.querySelector("[role=dialog]");
    if (step === 0 && !dialog && document.body.textContent.includes("No devices connected")) {
      button(document, "New Connection")?.click();
      step = 1;
    } else if (step === 1 && dialog) {
      const tab = button(dialog, "HTTP");
      if (tab && tab.getAttribute("aria-selected") !== "true") return tab.click();
      const field = dialog.querySelector("input[name=ip], input");
      if (field && field.value !== location.host) {               // React keeps its own copy of the value
        Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value").set.call(field, location.host);
        field.dispatchEvent(new Event("input", { bubbles: true }));
        return;
      }
      const go = button(dialog, "Connect");
      if (go && !go.disabled) { go.click(); step = 2; clearInterval(timer); }
    }
  }, 250);
})();
