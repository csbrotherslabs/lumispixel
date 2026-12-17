/* Enhance the existing server-rendered case form; no changes to its POST contract. */
(() => {
    "use strict";
    const disclosure = document.querySelector("[data-i13-create]");
    if (!disclosure || typeof HTMLDialogElement === "undefined" ||
        typeof HTMLDialogElement.prototype.showModal !== "function") return;

    const summary = disclosure.querySelector("summary");
    const form = disclosure.querySelector("[data-i13-create-form]");
    const cancel = form?.querySelector("[data-i13-cancel]");
    const workspace = disclosure.closest(".i13-workspace");
    if (!summary || !form || !cancel || !workspace) return;

    const trigger = document.createElement("button");
    trigger.type = "button";
    trigger.className = summary.className;
    trigger.append(...summary.childNodes);
    trigger.setAttribute("aria-haspopup", "dialog");
    trigger.setAttribute("aria-controls", "i13-create-dialog");

    const dialog = document.createElement("dialog");
    dialog.id = "i13-create-dialog";
    dialog.className = "i13-create-dialog";
    dialog.setAttribute("aria-labelledby", "i13-create-title");
    const title = document.createElement("h2");
    title.id = "i13-create-title";
    title.textContent = "New case";
    dialog.append(title, form);
    cancel.hidden = false;
    disclosure.replaceWith(trigger);
    workspace.append(dialog);

    trigger.addEventListener("click", () => {
        if (!dialog.open) {
            dialog.showModal();
            form.querySelector("select")?.focus({preventScroll: true});
        }
    });
    cancel.addEventListener("click", () => dialog.close());
    dialog.addEventListener("close", () => trigger.focus({preventScroll: true}));
})();
