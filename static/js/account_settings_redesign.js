(() => {
  const root = document.querySelector("[data-account-settings]");
  if (!root) return;
  const form = root.querySelector("[data-as-form]");
  const input = root.querySelector("[data-as-photo-input]");
  const clear = root.querySelector("[data-as-photo-clear]");
  const undo = root.querySelector("[data-as-undo-photo]");
  const photoStatus = root.querySelector("[data-as-photo-status]");
  const links = [...root.querySelectorAll("[data-as-nav]")];
  const sections = [...root.querySelectorAll("[data-as-section]")];
  const errorSummary = root.querySelector("[data-as-errors]");
  const images = [...root.querySelectorAll("[data-as-avatar-image]")];
  const original = images[0].getAttribute("src");
  const snapshot = () => {
    const data = new FormData(form);
    data.delete("settings_section");
    data.delete("csrfmiddlewaretoken");
    return new URLSearchParams(data).toString();
  };
  const originalData = snapshot();
  let objectURL = null, submitting = false, active = "profile";
  root.classList.add("as-enhanced");
  const selectSection = (name) => {
    if (!sections.some(section => section.dataset.asSection === name)) name = "profile";
    active = name;
    root.querySelector("[data-as-active-section]").value = name;
    sections.forEach(section => { section.hidden = section.dataset.asSection !== name; });
    links.forEach(link => {
      if (link.dataset.asNav === name) link.setAttribute("aria-current", "location");
      else link.removeAttribute("aria-current");
    });
    root.querySelector("[data-as-action-title]").textContent = name === "preferences" ? "Preference changes" : "Profile changes";
    root.querySelector("[data-as-save-text]").textContent = name === "preferences" ? "Save preferences" : "Save changes";
    updateStatus();
  };
  const dirty = () => input.files.length > 0 || Boolean(clear?.checked) || snapshot() !== originalData;
  function updateStatus() {
    const changed = dirty(), unsaved = changed || Boolean(errorSummary);
    root.querySelector("[data-as-change-status]").textContent = changed ? "Unsaved changes" : errorSummary ? "Changes not saved" : "No unsaved changes";
    const icon = root.querySelector("[data-as-status-icon]");
    icon.classList.toggle("is-dirty", unsaved);
    icon.querySelector("i").className = unsaved ? "bi bi-exclamation-circle" : "bi bi-check-lg";
    root.querySelector("[data-as-actions]").hidden = active === "security" && !unsaved;
  }
  const showPhoto = (url) => {
    images.forEach(img => {
      img.hidden = !url;
      if (url) img.src = url;
      else img.removeAttribute("src");
      img.parentElement.querySelector("[data-as-initials]").hidden = Boolean(url);
    });
  };
  const refreshPhoto = () => {
    if (objectURL) { URL.revokeObjectURL(objectURL); objectURL = null; }
    const file = input.files[0];
    if (file) {
      objectURL = URL.createObjectURL(file);
      showPhoto(objectURL);
      photoStatus.textContent = "New photo selected. Save changes to apply.";
    } else if (clear?.checked) {
      showPhoto(null);
      photoStatus.textContent = "Photo will be removed when you save.";
    } else {
      showPhoto(original);
      photoStatus.textContent = "";
    }
    undo.hidden = !file && !clear?.checked;
    if (clear) root.querySelector("[data-as-remove-text]").textContent = clear.checked ? "Keep photo" : "Remove";
    updateStatus();
  };
  input.addEventListener("change", () => {
    const file = input.files[0];
    if (file && (file.size > 5 * 1024 * 1024 || !["image/jpeg", "image/png", "image/webp"].includes(file.type))) {
      input.value = "";
      refreshPhoto();
      photoStatus.textContent = "Choose a JPG, PNG or WebP image no larger than 5 MB.";
      return;
    }
    if (file && clear) clear.checked = false;
    refreshPhoto();
  });
  clear?.addEventListener("change", () => { if (clear.checked) input.value = ""; refreshPhoto(); });
  undo.addEventListener("click", () => { input.value = ""; if (clear) clear.checked = false; refreshPhoto(); });
  form.addEventListener("input", updateStatus);
  form.addEventListener("change", updateStatus);
  form.addEventListener("submit", () => { submitting = true; });
  window.addEventListener("beforeunload", event => {
    if (submitting || (!dirty() && !errorSummary)) return;
    event.preventDefault(); event.returnValue = "";
  });
  const navigate = name => { if (window.location.hash !== "#" + name) history.replaceState(null, "", "#" + name); selectSection(name); };
  links.forEach(link => link.addEventListener("click", event => { event.preventDefault(); navigate(link.dataset.asNav); }));
  root.querySelector("[data-as-view-profile]").addEventListener("click", event => { event.preventDefault(); navigate("profile"); root.querySelector("#as-photo-title").scrollIntoView({block:"nearest"}); });
  window.addEventListener("hashchange", () => selectSection(window.location.hash.slice(1)));
  if (errorSummary) {
    errorSummary.querySelectorAll("a").forEach(link => link.addEventListener("click", event => {
      const target = document.getElementById(link.hash.slice(1));
      if (!target) return;
      event.preventDefault();
      navigate(target.closest("[data-as-section]")?.dataset.asSection || "profile");
      target.focus(); target.scrollIntoView({block:"center"});
    }));
    const firstError = root.querySelector(".as-field-error, #preferences .errorlist");
    selectSection(firstError?.closest("[data-as-section]")?.dataset.asSection || "profile");
  } else selectSection(window.location.hash.slice(1));
  if (clear?.checked) refreshPhoto();
  const restoreNativeTimezone = () => {
    const timezone = root.querySelector("#id_timezone");
    if (timezone && window.jQuery?.fn?.niceSelect) window.jQuery(timezone).niceSelect("destroy");
  };
  if (window.jQuery) window.jQuery(() => window.setTimeout(restoreNativeTimezone, 0));
})();
