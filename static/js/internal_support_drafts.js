"use strict";
document.querySelectorAll("[data-draft-picker]").forEach(function (picker) {
    const select = picker.querySelector("select");
    const button = picker.querySelector("[data-insert-draft]");
    const status = picker.querySelector("[data-draft-status]");
    const field = document.getElementById(picker.dataset.target);
    if (!field || !select || !button || !status) return;
    button.addEventListener("click", function () {
        if (!select.value) {
            status.textContent = "Choose a draft first.";
            return;
        }
        const text = field.value + (field.value ? "\n\n" : "") + select.value;
        if (text.length > field.maxLength) {
            status.textContent = "Draft would exceed the message limit.";
            return;
        }
        field.value = text;
        field.dispatchEvent(new Event("input", {bubbles: true}));
        field.focus();
        status.textContent = "Draft inserted. Review and edit before sending.";
    });
});
