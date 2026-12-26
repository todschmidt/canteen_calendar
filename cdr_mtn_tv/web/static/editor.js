(function () {
  const form = document.getElementById("menu-form");
  if (!form) {
    return;
  }

  const draftCount = Number(form.dataset.draftCount);
  const queueCount = Number(form.dataset.queueCount);
  const promoteError = document.getElementById("promote-error");

  function field(name) {
    return form.querySelector(`[name="${name}"]`);
  }

  function draftRow(index) {
    return field(`draft_${index}_name`)?.closest("tr");
  }

  function syncOutOfStockClass(index) {
    const row = draftRow(index);
    const oos = field(`draft_${index}_out_of_stock`);
    if (row && oos) {
      row.classList.toggle("out-of-stock", oos.checked);
    }
  }

  function clearDraftRow(index) {
    field(`draft_${index}_name`).value = "";
    field(`draft_${index}_abv`).value = "";
    field(`draft_${index}_price`).value = "";
    const oos = field(`draft_${index}_out_of_stock`);
    if (oos) {
      oos.checked = false;
    }
    syncOutOfStockClass(index);
    hidePromoteError();
  }

  function clearQueueRow(index) {
    field(`queue_${index}_name`).value = "";
    field(`queue_${index}_abv`).value = "";
    field(`queue_${index}_price`).value = "";
    field(`queue_${index}_notes`).value = "";
  }

  function findPromotionSlot() {
    for (let index = 0; index < draftCount; index += 1) {
      if (!field(`draft_${index}_name`).value.trim()) {
        return index;
      }
    }
    for (let index = 0; index < draftCount; index += 1) {
      const oos = field(`draft_${index}_out_of_stock`);
      if (oos && oos.checked) {
        return index;
      }
    }
    return null;
  }

  function showPromoteError() {
    if (promoteError) {
      promoteError.hidden = false;
      promoteError.scrollIntoView({ behavior: "smooth", block: "nearest" });
    }
  }

  function hidePromoteError() {
    if (promoteError) {
      promoteError.hidden = true;
    }
  }

  function promoteQueueRow(queueIndex) {
    const name = field(`queue_${queueIndex}_name`).value.trim();
    if (!name) {
      return;
    }

    const slot = findPromotionSlot();
    if (slot === null) {
      showPromoteError();
      return;
    }

    hidePromoteError();
    field(`draft_${slot}_name`).value = field(`queue_${queueIndex}_name`).value;
    field(`draft_${slot}_abv`).value = field(`queue_${queueIndex}_abv`).value;
    field(`draft_${slot}_price`).value = field(`queue_${queueIndex}_price`).value;
    const oos = field(`draft_${slot}_out_of_stock`);
    if (oos) {
      oos.checked = false;
    }
    syncOutOfStockClass(slot);
    clearQueueRow(queueIndex);
  }

  form.querySelectorAll("[data-clear-draft]").forEach((button) => {
    button.addEventListener("click", () => {
      clearDraftRow(Number(button.dataset.clearDraft));
    });
  });

  form.querySelectorAll("[data-clear-queue]").forEach((button) => {
    button.addEventListener("click", () => {
      clearQueueRow(Number(button.dataset.clearQueue));
    });
  });

  form.querySelectorAll("[data-promote-queue]").forEach((button) => {
    button.addEventListener("click", () => {
      promoteQueueRow(Number(button.dataset.promoteQueue));
    });
  });

  for (let index = 0; index < draftCount; index += 1) {
    const oos = field(`draft_${index}_out_of_stock`);
    if (oos) {
      oos.addEventListener("change", () => syncOutOfStockClass(index));
    }
  }

  const reloadStatus = document.getElementById("reload-status");
  const initialSnapshot = new URLSearchParams(new FormData(form)).toString();
  let leaving = false;

  function isDirty() {
    return new URLSearchParams(new FormData(form)).toString() !== initialSnapshot;
  }

  function showReloadPaused() {
    if (!reloadStatus) {
      return;
    }
    reloadStatus.hidden = false;
    reloadStatus.textContent = "Unsaved edits. Reload paused so they are not lost.";
  }

  form.addEventListener("submit", () => {
    leaving = true;
  });

  document.querySelectorAll(".refresh-menu").forEach((link) => {
    link.addEventListener("click", (event) => {
      if (isDirty() && !window.confirm("Reload menu from server? Unsaved changes will be lost.")) {
        event.preventDefault();
        return;
      }
      leaving = true;
    });
  });

  window.addEventListener("beforeunload", (event) => {
    if (leaving || !isDirty()) {
      return;
    }
    event.preventDefault();
    event.returnValue = "";
  });

  window.setInterval(() => {
    if (leaving) {
      return;
    }
    if (isDirty()) {
      showReloadPaused();
      return;
    }
    window.location.reload();
  }, 5 * 60 * 1000);
})();
