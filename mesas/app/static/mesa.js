(function () {
  const FOCUSABLE =
    'button:not([disabled]), [href], input:not([disabled]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])';
  let lastFocus = null;
  const inertBackground = new Set();

  function focusables(dialog) {
    const panel = dialog.querySelector(".mako-dialog-content") || dialog;
    return [...panel.querySelectorAll(FOCUSABLE)].filter(
      (el) => !el.matches(":disabled") && el.getClientRects().length > 0
    );
  }

  function openDialog(dialog, trigger = document.activeElement) {
    if (!dialog || !dialog.hidden) return;
    lastFocus = trigger;
    dialog.hidden = false;
    for (let current = dialog; current && current !== document.body; current = current.parentElement) {
      for (const sibling of current.parentElement.children) {
        if (sibling !== current && !sibling.inert) {
          sibling.inert = true;
          inertBackground.add(sibling);
        }
      }
    }
    const items = focusables(dialog);
    (items[0] || dialog.querySelector(".mako-dialog-content") || dialog).focus();
  }

  function closeDialog(dialog) {
    if (!dialog || dialog.hidden) return;
    dialog.hidden = true;
    for (const item of inertBackground) item.inert = false;
    inertBackground.clear();
    if (lastFocus && typeof lastFocus.focus === "function") lastFocus.focus();
    lastFocus = null;
  }

  document.addEventListener("click", (event) => {
    const closer = event.target.closest("[data-dialog-close]");
    if (!closer) return;
    const dialog = closer.closest(".mako-dialog");
    closeDialog(dialog);
  });

  document.addEventListener("keydown", (event) => {
    const dialog = document.querySelector(".mako-dialog:not([hidden])");
    if (!dialog) return;
    if (event.key === "Escape") {
      event.preventDefault();
      closeDialog(dialog);
      return;
    }
    if (event.key !== "Tab") return;
    const items = focusables(dialog);
    if (!items.length) {
      event.preventDefault();
      return;
    }
    const first = items[0];
    const last = items[items.length - 1];
    if (!items.includes(document.activeElement)) {
      event.preventDefault();
      (event.shiftKey ? last : first).focus();
    } else if (event.shiftKey && document.activeElement === first) {
      event.preventDefault();
      last.focus();
    } else if (!event.shiftKey && document.activeElement === last) {
      event.preventDefault();
      first.focus();
    }
  });

  window.SdaDialog = { open: openDialog, close: closeDialog };
})();

(function () {
  const body = document.body;
  if (!body.classList.contains("has-scene")) return;
  const match = getComputedStyle(body).backgroundImage.match(/url\(["']?(.*?)["']?\)/i);
  if (!match) return;
  const img = new Image();
  img.decoding = "async";
  img.onload = () => {
    const size = 32;
    const canvas = document.createElement("canvas");
    canvas.width = size;
    canvas.height = size;
    const ctx = canvas.getContext("2d", { willReadFrequently: true });
    if (!ctx) return;
    ctx.drawImage(img, 0, 0, size, size);
    const data = ctx.getImageData(0, 0, size, size).data;
    let total = 0;
    for (let i = 0; i < data.length; i += 4) {
      total += 0.2126 * data[i] + 0.7152 * data[i + 1] + 0.0722 * data[i + 2];
    }
    const luma = total / (size * size) / 255;
    body.classList.toggle("scene-light", luma >= 0.55);
  };
  img.src = match[1];
})();

(function () {
  const catalogEl = document.getElementById("node-catalog");
  const form = document.getElementById("sheet-form");
  if (!catalogEl || !form) return;
  const catalog = JSON.parse(catalogEl.textContent);
  const byId = Object.fromEntries(catalog.map((node) => [node.id, node]));
  const attrsOrder = ["FOR", "DES", "CON", "INT", "SAB", "CAR"];
  const summary = document.getElementById("client-errors");
  const ready = document.getElementById("ready-state");
  let interacted = false;

  function attrCost(score) {
    if (score < 0) return -attrCost(-score);
    let total = 0;
    for (let point = 1; point <= score; point += 1) {
      if (point <= 3) total += 1;
      else if (point <= 5) total += 2;
      else if (point <= 7) total += 3;
      else if (point === 8) total += 4;
      else if (point === 9) total += 5;
      else total += 6;
    }
    return total;
  }

  function readValue(id) {
    const el = document.getElementById(id);
    return el?.value ?? "";
  }

  function fieldError(id, message) {
    const output = document.getElementById(`${id}-error`);
    const input = document.getElementById(id);
    if (output) {
      output.textContent = message || "";
      if (!output.id) output.id = `${id}-error`;
    }
    if (!input) return;
    input.setAttribute("aria-invalid", message ? "true" : "false");
    const describedBy = (input.getAttribute("aria-describedby") || "")
      .split(/\s+/)
      .filter(Boolean)
      .filter((token) => token !== `${id}-error`);
    if (message) describedBy.push(`${id}-error`);
    if (describedBy.length) input.setAttribute("aria-describedby", describedBy.join(" "));
    else input.removeAttribute("aria-describedby");
  }

  function setMeter(progressId, fillId, value, max, over) {
    const progress = document.getElementById(progressId);
    const fill = document.getElementById(fillId);
    const safeMax = Math.max(1, Number(max) || 1);
    const safeValue = Math.max(0, Number(value) || 0);
    if (progress) {
      progress.max = safeMax;
      progress.value = Math.min(safeValue, safeMax);
      progress.classList.toggle("is-over", over);
    }
    if (fill) {
      fill.style.width = `${Math.min(100, (safeValue / safeMax) * 100)}%`;
      if (over) fill.setAttribute("data-full", "true");
      else fill.removeAttribute("data-full");
    }
  }

  function refresh(showErrors) {
    const errors = [];
    const level = Number(readValue("level"));
    const safeLevel = Number.isInteger(level) && level >= 1 && level <= 20 ? level : 1;
    const attrs = {};
    document.querySelectorAll(".attr-input").forEach((input) => {
      attrs[input.dataset.attr] = input.valueAsNumber;
    });

    const name = readValue("character-name");
    fieldError("character-name", "");
    fieldError("concept", "");
    fieldError("level", "");
    fieldError("notes", "");
    fieldError("armor-tier", "");
    fieldError("armor-bonus", "");
    attrsOrder.forEach((attr) => fieldError(`attr-${attr}`, ""));
    ["general-error", "nodes-error", "armor-error"].forEach((id) => {
      const output = document.getElementById(id);
      if (output) output.textContent = "";
    });

    if (!name.trim()) errors.push({ id: "character-name", message: "Diga o nome do personagem." });
    if (name.length > 80) errors.push({ id: "character-name", message: "O nome passa de 80 caracteres." });
    if (readValue("concept").length > 500) {
      errors.push({ id: "concept", message: "O conceito passa de 500 caracteres." });
    }
    if (!Number.isInteger(level) || level < 1 || level > 20) {
      errors.push({ id: "level", message: "O nível deve ficar entre 1 e 20." });
    }

    let spent = 0;
    attrsOrder.forEach((attr) => {
      const value = attrs[attr];
      if (!Number.isInteger(value) || value < -10 || value > 10) {
        errors.push({ id: `attr-${attr}`, message: `${attr} deve ficar entre −10 e +10.` });
      } else if (safeLevel === 1 && value > 4) {
        errors.push({ id: `attr-${attr}`, message: `${attr} não passa de +4 no nível 1.` });
      } else if (safeLevel === 1 && value < -4) {
        errors.push({ id: `attr-${attr}`, message: `${attr} não passa de −4 no nível 1.` });
      }
      const score = Math.max(-10, Math.min(10, Number.isFinite(value) ? value : 0));
      spent += attrCost(score);
    });
    const attrBudget = 10 + (safeLevel - 1);
    if (spent > attrBudget) {
      errors.push({ id: "attr-FOR", message: `Atributos gastam ${spent}; o limite é ${attrBudget}.` });
    }

    const chosen = new Set(
      [...document.querySelectorAll(".node-check:checked")].map((input) => input.value)
    );
    let roots = 0;
    let others = 0;
    chosen.forEach((id) => {
      const node = byId[id];
      if (!node) return;
      if (node.is_root) roots += 1;
      else others += 1;
    });
    const pd = (roots > 0 ? roots - 1 : 0) + others;
    const pdBudget = Math.max(0, safeLevel - 1);
    if (!roots) errors.push({ id: "disciplines-section", message: "Escolha ao menos uma raiz." });
    if (pd > pdBudget) {
      errors.push({ id: "disciplines-section", message: `Disciplinas gastam ${pd} PD; o limite é ${pdBudget}.` });
    }

    const attrLeft = document.getElementById("attr-left");
    const pdLeft = document.getElementById("pd-left");
    if (attrLeft) attrLeft.textContent = `${spent} / ${attrBudget}`;
    if (pdLeft) pdLeft.textContent = `${pd} / ${pdBudget}`;
    attrLeft.classList.toggle("is-over", spent > attrBudget);
    pdLeft.classList.toggle("is-over", pd > pdBudget);
    setMeter("attr-meter", "attr-meter-fill", spent, attrBudget, spent > attrBudget);
    setMeter("pd-meter", "pd-meter-fill", pd, Math.max(1, pdBudget), pd > pdBudget);

    document.querySelectorAll(".skill-node").forEach((orb) => {
      const node = byId[orb.dataset.id];
      if (!node) return;
      const missingParent = node.parent_id && !chosen.has(node.parent_id);
      const missingAttrs = Object.entries(node.requires || {})
        .filter(([key, minimum]) => (attrs[key] || 0) < minimum)
        .map(([key, minimum]) => `${key} ${minimum}`);
      const locked = Boolean(missingParent || missingAttrs.length);
      const checkbox = orb.parentElement.querySelector(".node-check");
      const reason = missingParent
        ? `Exige ${byId[node.parent_id].name}`
        : missingAttrs.length ? `Exige ${missingAttrs.join(", ")}` : "";
      const blocked = locked && !checkbox.checked;
      orb.classList.toggle("locked", blocked);
      orb.classList.toggle("active", checkbox.checked);
      orb.setAttribute("aria-pressed", checkbox.checked ? "true" : "false");
      orb.dataset.reason = reason;
      checkbox.disabled = blocked;
      if (checkbox.checked && locked) {
        errors.push({ id: "disciplines-section", message: `${node.name}: ${reason.toLowerCase()}.` });
      }
    });

    const pickedGeneral = form.querySelector('input[name="general"]:checked');
    if (!pickedGeneral) {
      errors.push({ id: "general-section", message: "Escolha uma habilidade geral." });
    }

    const armor = document.getElementById("armor-tier");
    const armorOption = armor.options[armor.selectedIndex];
    const armorBonus = document.getElementById("armor-bonus");
    const min = Number(armorOption.dataset.min);
    const max = Number(armorOption.dataset.max);
    const forRequired = Number(armorOption.dataset.for);
    armorBonus.min = String(min);
    armorBonus.max = String(max);
    const bonus = armorBonus.valueAsNumber;
    if (!Number.isInteger(bonus) || bonus < min || bonus > max) {
      errors.push({ id: "armor-bonus", message: `${armorOption.textContent.trim()} aceita bônus de +${min} a +${max}.` });
    }
    if ((attrs.FOR || 0) < forRequired) {
      errors.push({ id: "armor-tier", message: `${armorOption.textContent.trim()} exige FOR ${forRequired}.` });
    }
    if (readValue("notes").length > 4000) {
      errors.push({ id: "notes", message: "As notas passam de 4000 caracteres." });
    }

    if (showErrors) {
      errors.forEach((error) => {
        if (error.id.startsWith("attr-") || ["character-name", "concept", "level", "notes"].includes(error.id)) {
          fieldError(error.id, error.message);
        }
      });
      const generalError = errors.find((error) => error.id === "general-section");
      const nodesError = errors.find((error) => error.id === "disciplines-section");
      const armorError = errors.find((error) => error.id === "armor-bonus" || error.id === "armor-tier");
      document.getElementById("general-error").textContent = generalError ? generalError.message : "";
      document.getElementById("nodes-error").textContent = nodesError ? nodesError.message : "";
      const armorOut = document.getElementById("armor-error");
      if (armorOut) armorOut.textContent = armorError ? armorError.message : "";
      if (armorError) fieldError(armorError.id, armorError.message);
      summary.hidden = errors.length === 0;
      summary.querySelector("ul").innerHTML = errors
        .map((error) => `<li><a href="#${error.id}">${error.message}</a></li>`)
        .join("");
    }
    ready.textContent = errors.length
      ? `${errors.length} ${errors.length === 1 ? "ajuste pendente" : "ajustes pendentes"}`
      : "Ficha pronta para enviar.";
    ready.classList.toggle("is-ready", errors.length === 0);
    const submitHint = document.getElementById("submit-hint");
    if (submitHint && !errors.length) {
      submitHint.hidden = true;
      submitHint.textContent = "";
    }
    return errors;
  }

  ["input", "change"].forEach((eventName) => {
    form.addEventListener(eventName, () => {
      interacted = true;
      refresh(true);
      syncPerk();
    });
  });
  form.addEventListener("submit", (event) => {
    const errors = refresh(true);
    const submitHint = document.getElementById("submit-hint");
    if (errors.length) {
      event.preventDefault();
      summary.hidden = false;
      if (submitHint) {
        submitHint.hidden = false;
        submitHint.textContent =
          errors.length === 1
            ? errors[0].message
            : `${errors.length} ajustes pendentes — veja o resumo da ficha.`;
      }
      const rect = summary.getBoundingClientRect();
      const inView = rect.top >= 0 && rect.bottom <= window.innerHeight;
      if (!inView) summary.scrollIntoView({ block: "start", behavior: "auto" });
      summary.focus({ preventScroll: true });
      return;
    }
    if (submitHint) {
      submitHint.hidden = true;
      submitHint.textContent = "";
    }
  });

  const filter = document.getElementById("node-filter");
  function applyFilter() {
    if (!filter) return;
    const query = readValue("node-filter").trim().toLowerCase();
    document.querySelectorAll(".stree-item").forEach((item) => {
      const own = (item.dataset.search || "").includes(query);
      const child = [...item.querySelectorAll(".stree-item")].some((nested) => (nested.dataset.search || "").includes(query));
      item.classList.toggle("is-dim", Boolean(query) && !own && !child);
    });
  }
  if (filter) filter.addEventListener("input", applyFilter);

  const domainTabs = document.getElementById("domain-tabs");
  if (domainTabs) {
    const tabs = [...domainTabs.querySelectorAll(".mako-tabs-tab")];
    tabs.forEach((tab, index) => {
      const select = () => {
        const panelId = tab.dataset.panel;
        tabs.forEach((item) => {
          const selected = item === tab;
          if (selected) item.setAttribute("data-selected", "");
          else item.removeAttribute("data-selected");
          item.setAttribute("aria-selected", selected ? "true" : "false");
          item.tabIndex = selected ? 0 : -1;
        });
        domainTabs.querySelectorAll(".domain-panel").forEach((panel) => {
          panel.hidden = panel.dataset.panel !== panelId;
        });
      };
      tab.tabIndex = index === 0 ? 0 : -1;
      tab.addEventListener("click", select);
      tab.addEventListener("keydown", (event) => {
        let next;
        if (event.key === "ArrowRight") next = (index + 1) % tabs.length;
        else if (event.key === "ArrowLeft") next = (index + tabs.length - 1) % tabs.length;
        else if (event.key === "Home") next = 0;
        else if (event.key === "End") next = tabs.length - 1;
        else return;
        event.preventDefault();
        tabs[next].click();
        tabs[next].focus();
      });
    });
  }

  const perkDialog = document.getElementById("perk-dialog");
  const perkToggle = document.getElementById("perk-toggle");
  function currentOrb() {
    const id = perkDialog && perkDialog.dataset.nodeId;
    return id ? form.querySelector(`.skill-node[data-id="${CSS.escape(id)}"]`) : null;
  }
  function syncPerk() {
    const orb = currentOrb();
    if (!orb || !perkToggle) return;
    const checkbox = orb.parentElement.querySelector(".node-check");
    const blocked = orb.classList.contains("locked");
    perkToggle.disabled = blocked;
    perkToggle.textContent = checkbox.checked ? "Tirar da ficha" : blocked ? orb.dataset.reason || "Bloqueado" : "Colocar na ficha";
    document.getElementById("perk-req").textContent = blocked ? orb.dataset.reason : orb.dataset.req;
  }
  form.addEventListener("click", (event) => {
    const orb = event.target.closest(".skill-node");
    if (!orb || !perkDialog) return;
    perkDialog.dataset.nodeId = orb.dataset.id;
    const perkIcon = document.getElementById("perk-icon");
    if (perkIcon) {
      const icon = (orb.querySelector(".node-icon")?.textContent || orb.dataset.icon || "").trim();
      perkIcon.textContent = icon;
      perkIcon.setAttribute("aria-hidden", "true");
      perkIcon.hidden = !icon;
    }
    document.getElementById("perk-title").textContent = orb.dataset.name || "";
    document.getElementById("perk-cost").textContent = orb.dataset.cost || "";
    document.getElementById("perk-detail").textContent = orb.dataset.detail || "";
    syncPerk();
    window.SdaDialog.open(perkDialog);
  });
  if (perkToggle) {
    perkToggle.addEventListener("click", () => {
      const orb = currentOrb();
      if (!orb || orb.classList.contains("locked")) return;
      const checkbox = orb.parentElement.querySelector(".node-check");
      checkbox.checked = !checkbox.checked;
      checkbox.disabled = false;
      interacted = true;
      refresh(true);
      syncPerk();
    });
  }
  refresh(interacted);
})();

(function () {
  const dialog = document.getElementById("disc-dialog");
  if (!dialog) return;
  const icon = document.getElementById("disc-icon");
  const title = document.getElementById("disc-title");
  const branch = document.getElementById("disc-branch");
  const req = document.getElementById("disc-req");
  const cost = document.getElementById("disc-cost");
  const detail = document.getElementById("disc-detail");
  const forks = document.getElementById("disc-forks");
  const forksTitle = dialog.querySelector(".disc-forks-title");
  const useBtn = document.getElementById("disc-use");
  let current = null;

  document.addEventListener("click", (event) => {
    const button = event.target.closest(".disc-open");
    if (!button) return;
    current = button;
    if (icon) {
      const glyph = (button.querySelector(".node-icon")?.textContent || button.dataset.icon || "").trim();
      icon.textContent = glyph;
      icon.setAttribute("aria-hidden", "true");
      icon.hidden = !glyph;
    }
    title.textContent = button.dataset.name || "";
    branch.textContent = button.dataset.branch || "";
    const general = button.classList.contains("general-open");
    req.textContent = general ? "" : button.dataset.req ? `Requisitos: ${button.dataset.req}` : "Requisitos: nenhum";
    req.hidden = general;
    cost.textContent = button.dataset.cost ? `Custo: ${button.dataset.cost}` : "";
    detail.textContent = button.dataset.detail || "Sem descrição.";
    const template = button.parentElement.querySelector(".disc-forks");
    forks.replaceChildren(template ? template.content.cloneNode(true) : document.createTextNode(""));
    if (forksTitle) forksTitle.hidden = general;
    forks.hidden = general;
    if (useBtn) useBtn.hidden = button.dataset.usable !== "1";
    window.SdaDialog.open(dialog);
  });

  if (useBtn) {
    useBtn.addEventListener("click", () => {
      if (!current || current.dataset.usable !== "1") return;
      window.SdaDialog.close(dialog);
      window.SdaUse?.open(current);
    });
  }
})();

(function () {
  const dialog = document.getElementById("use-dialog");
  const catalogEl = document.getElementById("use-targets");
  if (!dialog || !catalogEl) return;
  const targets = JSON.parse(catalogEl.textContent);
  const title = document.getElementById("use-title");
  const detail = document.getElementById("use-detail");
  const modesBox = document.getElementById("use-modes");
  const targetsBox = document.getElementById("use-targets-box");
  const targetsLabel = document.getElementById("use-targets-label");
  const targetList = document.getElementById("use-target-list");
  const error = document.getElementById("use-error");
  const confirm = document.getElementById("use-confirm");
  const resultModal = document.getElementById("roll-modal");
  const resultTitle = document.getElementById("roll-modal-title");
  const resultDetail = document.getElementById("roll-modal-detail");
  const resultNote = document.getElementById("roll-modal-note");
  let current = null;

  function selectedMode() {
    return modesBox.querySelector("input[name='use-mode']:checked")?.value || "";
  }

  function needsPick() {
    if (!current || current.dataset.pick !== "1") return false;
    if (current.dataset.modes && selectedMode() === "ask") return false;
    return true;
  }

  function fillTargets() {
    const max = Number(current.dataset.max || 0);
    const heal = current.dataset.heal === "1";
    targetsLabel.textContent = heal ? "Quem curar" : "Quem recebe";
    targetList.replaceChildren();
    targets.forEach((item) => {
      const label = document.createElement("label");
      label.className = "check";
      const input = document.createElement("input");
      input.type = max === 1 ? "radio" : "checkbox";
      input.name = "use-target";
      input.value = String(item.id);
      label.append(input, document.createTextNode(item.name));
      targetList.append(label);
    });
    targetsBox.hidden = !needsPick();
  }

  function fillModes() {
    const modes = (current.dataset.modes || "").split(",").filter(Boolean);
    modesBox.replaceChildren();
    if (!modes.length) {
      modesBox.hidden = true;
      return;
    }
    modes.forEach((mode, index) => {
      const label = document.createElement("label");
      label.className = "check";
      const input = document.createElement("input");
      input.type = "radio";
      input.name = "use-mode";
      input.value = mode;
      input.checked = index === 0;
      const text = mode === "ask" ? "Pergunta a espírito" : "Curar";
      label.append(input, document.createTextNode(text));
      modesBox.append(label);
    });
    modesBox.hidden = false;
    modesBox.querySelectorAll("input").forEach((input) => {
      input.addEventListener("change", fillTargets);
    });
  }

  function showError(message) {
    error.hidden = !message;
    error.textContent = message || "";
  }

  function showResult(data) {
    if (!resultModal) {
      window.location.reload();
      return;
    }
    resultTitle.textContent = data.summary || "Uso";
    resultDetail.textContent = data.detail || "Não deu para usar.";
    resultNote.textContent = data.note || "";
    resultModal.dataset.reload = data.reload ? "true" : "";
    window.SdaDialog.open(resultModal, confirm);
  }

  window.SdaUse = {
    open(button) {
      if (!button || button.dataset.usable !== "1") return;
      current = button;
      title.textContent = `Usar ${button.dataset.name || ""}`.trim();
      detail.textContent = button.dataset.detail || "";
      showError("");
      fillModes();
      fillTargets();
      window.SdaDialog.open(dialog, button);
    },
  };

  confirm.addEventListener("click", async () => {
    if (!current || dialog.dataset.pending) return;
    const picked = [...targetList.querySelectorAll("input:checked")].map((input) => input.value);
    if (needsPick() && !picked.length) {
      showError(current.dataset.heal === "1" ? "Escolha quem curar." : "Escolha a ficha.");
      return;
    }
    const max = Number(current.dataset.max || 0);
    if (needsPick() && max && picked.length > max) {
      showError(`Escolha no máximo ${max}.`);
      return;
    }
    dialog.dataset.pending = "true";
    confirm.disabled = true;
    const body = new URLSearchParams();
    body.set("csrf", dialog.dataset.csrf || "");
    body.set("ability", current.dataset.ability || "");
    const mode = selectedMode();
    if (mode) body.set("mode", mode);
    picked.forEach((id) => body.append("target", id));
    try {
      const response = await fetch(dialog.dataset.action, {
        method: "POST",
        headers: {
          Accept: "application/json",
          "Content-Type": "application/x-www-form-urlencoded",
        },
        body,
      });
      const data = await response.json();
      window.SdaDialog.close(dialog);
      showResult(data);
    } catch {
      showError("Não deu para usar.");
    } finally {
      confirm.disabled = false;
      delete dialog.dataset.pending;
    }
  });

  if (resultModal) {
    const reloadIfNeeded = () => {
      if (resultModal.dataset.reload === "true") window.location.reload();
    };
    resultModal.addEventListener("click", (event) => {
      if (!event.target.closest("[data-dialog-close]")) return;
      reloadIfNeeded();
    });
    document.addEventListener("keydown", (event) => {
      if (event.key === "Escape") reloadIfNeeded();
    });
  }
})();

(function () {
  const modal = document.getElementById("roll-modal");
  if (!modal || !document.querySelector(".roll-form")) return;
  const title = document.getElementById("roll-modal-title");
  const detail = document.getElementById("roll-modal-detail");
  const note = document.getElementById("roll-modal-note");
  const close = document.getElementById("roll-modal-close");

  function show(data, trigger) {
    title.textContent = data.summary || "Rolagem";
    detail.textContent = data.detail || "Não deu para rolar.";
    note.textContent = data.note || "";
    window.SdaDialog.open(modal, trigger);
    close.focus();
  }

  document.addEventListener("submit", async (event) => {
    const form = event.target.closest(".roll-form");
    if (!form) return;
    const submitter = event.submitter;
    if (!submitter) return;
    event.preventDefault();
    if (modal.dataset.pending) return;
    modal.dataset.pending = "true";
    const body = new URLSearchParams(new FormData(form));
    if (submitter.name) body.set(submitter.name, submitter.value);
    submitter.disabled = true;
    try {
      const response = await fetch(form.action, {
        method: "POST",
        headers: {
          Accept: "application/json",
          "Content-Type": "application/x-www-form-urlencoded",
        },
        body,
      });
      const data = await response.json();
      show(data, submitter);
    } catch {
      show({ summary: "Rolagem", detail: "Não deu para rolar." }, submitter);
    } finally {
      submitter.disabled = false;
      delete modal.dataset.pending;
    }
  });
})();

(function () {
  const block = document.querySelector("[data-notes]");
  if (!block) return;
  const body = block.querySelector(".notes");
  const more = block.querySelector("[data-notes-more]");
  if (!body || !more) return;

  function fits() {
    block.classList.add("is-clamped");
    const overflow = body.scrollHeight > body.clientHeight + 4;
    if (!overflow) block.classList.remove("is-clamped");
    more.hidden = !overflow;
  }

  more.addEventListener("click", () => {
    const open = block.classList.toggle("is-open");
    if (open) block.classList.remove("is-clamped");
    else block.classList.add("is-clamped");
    more.setAttribute("aria-expanded", open ? "true" : "false");
    more.textContent = open ? "Mostrar menos" : "Mostrar mais";
    if (!open) more.scrollIntoView({ block: "nearest" });
  });

  fits();
  window.addEventListener("resize", () => {
    if (!block.classList.contains("is-open")) fits();
  });
  if (document.fonts?.ready) document.fonts.ready.then(() => {
    if (!block.classList.contains("is-open")) fits();
  });
})();

(function () {
  const field = document.querySelector(".notes-field");
  const textarea = document.getElementById("notes");
  const editor = document.getElementById("notes-editor");
  const toolbar = document.querySelector("[data-notes-toolbar]");
  const form = document.getElementById("sheet-form");
  if (!field || !textarea || !editor || !toolbar || !form) return;

  const linkbar = document.querySelector("[data-notes-linkbar]");
  const linkUrl = document.getElementById("notes-link-url");
  const help = document.getElementById("notes-help");
  const label = document.getElementById("notes-label");
  let savedRange = null;
  let restoring = false;

  field.classList.add("is-rich");
  editor.hidden = false;
  toolbar.hidden = false;
  textarea.hidden = true;
  textarea.tabIndex = -1;
  textarea.setAttribute("aria-hidden", "true");
  if (help) help.textContent = "Selecione o texto e toque nos botões para formatar.";
  if (label) {
    label.addEventListener("click", (event) => {
      event.preventDefault();
      editor.focus();
    });
  }

  function markEmpty() {
    editor.classList.toggle("is-empty", !editor.textContent.replace(/\u00a0/g, " ").trim());
  }

  function saveRange() {
    if (restoring) return;
    const selection = window.getSelection();
    if (!selection || !selection.rangeCount) return;
    const range = selection.getRangeAt(0);
    if (editor.contains(range.commonAncestorContainer)) savedRange = range.cloneRange();
  }

  function restoreRange() {
    restoring = true;
    editor.focus();
    if (savedRange) {
      const selection = window.getSelection();
      selection.removeAllRanges();
      selection.addRange(savedRange);
    }
    restoring = false;
  }

  function inlineMarkdown(node) {
    if (node.nodeType === Node.TEXT_NODE) return node.nodeValue.replace(/\u00a0/g, " ");
    if (node.nodeType !== Node.ELEMENT_NODE) return "";
    const tag = node.tagName.toLowerCase();
    const inner = [...node.childNodes].map(inlineMarkdown).join("");
    if (tag === "br") return "\n";
    if (tag === "strong" || tag === "b") return inner ? `**${inner}**` : "";
    if (tag === "em" || tag === "i") return inner ? `*${inner}*` : "";
    if (tag === "code") return inner ? `\`${inner}\`` : "";
    if (tag === "a") {
      const href = node.getAttribute("href") || "";
      if (!/^(https?:|mailto:)/i.test(href)) return inner;
      return `[${inner || href}](${href})`;
    }
    return inner;
  }

  function listMarkdown(list, ordered) {
    return [...list.children]
      .filter((child) => child.tagName === "LI")
      .map((item, index) => {
        const prefix = ordered ? `${index + 1}. ` : "- ";
        const parts = [];
        const nested = [];
        for (const child of item.childNodes) {
          if (child.nodeType === Node.ELEMENT_NODE && /^(UL|OL)$/.test(child.tagName)) {
            nested.push(listMarkdown(child, child.tagName === "OL"));
          } else if (child.nodeType === Node.ELEMENT_NODE && /^(P|DIV)$/.test(child.tagName)) {
            parts.push([...child.childNodes].map(inlineMarkdown).join(""));
          } else {
            parts.push(inlineMarkdown(child));
          }
        }
        const lines = [prefix + parts.join("").trim()];
        nested.forEach((block) => {
          block.split("\n").forEach((line) => lines.push(`  ${line}`));
        });
        return lines.join("\n");
      })
      .join("\n");
  }

  function blockMarkdown(node) {
    if (node.nodeType === Node.TEXT_NODE) {
      const text = node.nodeValue.replace(/\u00a0/g, " ").trim();
      return text;
    }
    if (node.nodeType !== Node.ELEMENT_NODE) return "";
    const tag = node.tagName.toLowerCase();
    if (tag === "br") return "";
    if (tag === "ul") return listMarkdown(node, false);
    if (tag === "ol") return listMarkdown(node, true);
    if (tag === "blockquote") {
      const inner = [...node.childNodes].map(blockMarkdown).filter(Boolean).join("\n");
      return inner
        .split("\n")
        .map((line) => `> ${line}`)
        .join("\n");
    }
    if (tag === "pre") return `\`\`\`\n${node.textContent.replace(/\n$/, "")}\n\`\`\``;
    if (tag === "h1" || tag === "h2" || tag === "h3") return `### ${[...node.childNodes].map(inlineMarkdown).join("").trim()}`;
    if (tag === "h4") return `#### ${[...node.childNodes].map(inlineMarkdown).join("").trim()}`;
    if (tag === "hr") return "---";
    if (tag === "p" || tag === "div") {
      const blocks = [...node.childNodes].some(
        (child) => child.nodeType === Node.ELEMENT_NODE && /^(P|DIV|UL|OL|H[1-4]|BLOCKQUOTE|PRE|HR)$/.test(child.tagName)
      );
      if (blocks) return [...node.childNodes].map(blockMarkdown).filter(Boolean).join("\n\n");
      return [...node.childNodes].map(inlineMarkdown).join("").trim();
    }
    return inlineMarkdown(node).trim();
  }

  function editorMarkdown() {
    const chunks = [];
    let buffer = [];
    const flush = () => {
      const text = buffer.join("").trim();
      if (text) chunks.push(text);
      buffer = [];
    };
    for (const node of editor.childNodes) {
      const block = node.nodeType === Node.ELEMENT_NODE && /^(P|DIV|UL|OL|H1|H2|H3|H4|BLOCKQUOTE|PRE|HR)$/.test(node.tagName);
      if (block) {
        flush();
        const text = blockMarkdown(node);
        if (text) chunks.push(text);
      } else {
        buffer.push(inlineMarkdown(node));
      }
    }
    flush();
    return chunks.join("\n\n").trim();
  }

  function sync() {
    textarea.value = editorMarkdown();
    markEmpty();
    toolbar.querySelectorAll("[data-cmd]").forEach((button) => {
      const cmd = button.dataset.cmd;
      if (cmd === "bold" || cmd === "italic") {
        button.setAttribute("aria-pressed", document.queryCommandState(cmd) ? "true" : "false");
      }
    });
  }

  function emit() {
    sync();
    textarea.dispatchEvent(new Event("input", { bubbles: true }));
  }

  function safeHref(value) {
    const text = value.trim();
    if (!text) return "";
    if (/[\s"'<>]/.test(text)) return "";
    if (/^(https?:|mailto:)/i.test(text)) return text;
    if (/^[\w.-]+\.[a-z]{2,}([/:?#].*)?$/i.test(text)) return `https://${text}`;
    return "";
  }

  function closeLinkbar() {
    if (!linkbar) return;
    linkbar.hidden = true;
    if (linkUrl) linkUrl.value = "";
  }

  toolbar.addEventListener("mousedown", (event) => {
    if (event.target.closest("button")) event.preventDefault();
  });

  toolbar.addEventListener("click", (event) => {
    const button = event.target.closest("[data-cmd]");
    if (!button) return;
    restoreRange();
    const cmd = button.dataset.cmd;
    if (cmd === "link") {
      if (!linkbar || !linkUrl) return;
      linkbar.hidden = false;
      linkUrl.focus();
      return;
    }
    if (cmd === "formatBlock") document.execCommand("formatBlock", false, button.dataset.value);
    else document.execCommand(cmd, false, null);
    saveRange();
    emit();
  });

  if (linkbar && linkUrl) {
    linkbar.querySelector("[data-notes-link-ok]")?.addEventListener("click", () => {
      const href = safeHref(linkUrl.value);
      if (!href) {
        linkUrl.focus();
        return;
      }
      restoreRange();
      const selection = window.getSelection();
      if (!selection || selection.isCollapsed) {
        document.execCommand("insertHTML", false, `<a href="${href.replace(/"/g, "")}">${href.replace(/</g, "")}</a>`);
      } else {
        document.execCommand("createLink", false, href);
      }
      closeLinkbar();
      saveRange();
      emit();
    });
    linkbar.querySelector("[data-notes-link-cancel]")?.addEventListener("click", () => {
      closeLinkbar();
      restoreRange();
    });
    linkUrl.addEventListener("keydown", (event) => {
      if (event.key === "Enter") {
        event.preventDefault();
        linkbar.querySelector("[data-notes-link-ok]")?.click();
      }
    });
  }

  editor.addEventListener("keyup", saveRange);
  editor.addEventListener("mouseup", saveRange);
  document.addEventListener("selectionchange", saveRange);
  editor.addEventListener("input", () => {
    saveRange();
    emit();
  });
  editor.addEventListener("paste", (event) => {
    event.preventDefault();
    const text = event.clipboardData?.getData("text/plain") || "";
    document.execCommand("insertText", false, text);
  });
  form.addEventListener("submit", sync, true);
  markEmpty();
  sync();
})();
