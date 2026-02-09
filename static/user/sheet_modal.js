/* static/user/sheet_modal.js */
(function () {
  "use strict";

  // =====================================================
  // DOM
  // =====================================================
  const M = {
    root: document.getElementById("sheetModal"),
    backdrop: document.getElementById("sheetModalBackdrop"),
    close: document.getElementById("sheetModalClose"),
    cancel: document.getElementById("sheetModalCancel"),
    save: document.getElementById("sheetModalSave"),

    title: document.getElementById("sheetModalTitle"),
    typeChip: document.getElementById("sheetTypeChip"),

    typeSelect: document.getElementById("sheetType"),
    nameSelect: document.getElementById("sheetName"),

    thickness: document.getElementById("sheetThicknessMm"),

    width: document.getElementById("sheetWidthMm"),
    height: document.getElementById("sheetHeightMm"),
    weightManual: document.getElementById("sheetWeightKg"),

    punchEnable: document.getElementById("sheetPunchEnable"),
    punchLength: document.getElementById("sheetPunchLengthMm"),
    punchLifts: document.getElementById("sheetPunchLifts"),

    outWeight: document.getElementById("sheetOutWeight"),
    errorBox: document.getElementById("sheetModalError"),
    errorText: document.getElementById("sheetModalErrorText")
  };

  if (!M.root) return;

  // =====================================================
  // Constants
  // =====================================================
  const DENSITY = 7.9e-6; // kg / mm3

  // =====================================================
  // State
  // =====================================================
  let currentLine = null;
  let context = null;
  /*
    context = {
      mode: "sheet" | "plate" | "lachaki",
      names: [string],
      price_per_kg_by_thickness: { "2": 120000 }
    }
  */

  // =====================================================
  // Helpers
  // =====================================================
  function num(x, d) {
    const n = Number(x);
    return Number.isFinite(n) ? n : (d === undefined ? 0 : d);
  }

  function round2(x) {
    return Math.round((x || 0) * 100) / 100;
  }

  function showError(msg) {
    M.errorText.textContent = msg || "خطا";
    M.errorBox.classList.remove("hidden");
  }

  function clearError() {
    M.errorBox.classList.add("hidden");
    M.errorText.textContent = "";
  }

  function calcWeight() {
    // اگر وزن دستی وارد شده، اولویت دارد
    const manual = num(M.weightManual.value, 0);
    if (manual > 0) return round2(manual);

    const w = num(M.width.value, 0);
    const h = num(M.height.value, 0);
    const t = num(M.thickness.value, 0);

    if (w <= 0 || h <= 0 || t <= 0) return 0;

    const volume = w * h * t; // mm3
    return round2(volume * DENSITY);
  }

  function preview() {
    const w = calcWeight();
    M.outWeight.textContent = w > 0 ? w.toLocaleString() : "—";
  }

  // =====================================================
  // Bind preview
  // =====================================================
  [
    M.width, M.height, M.thickness,
    M.weightManual,
    M.punchLength, M.punchLifts
  ].forEach(el => {
    if (!el) return;
    el.addEventListener("input", preview);
    el.addEventListener("change", preview);
  });

  // =====================================================
  // Save
  // =====================================================
  M.save.addEventListener("click", () => {
    clearError();
    if (!currentLine || !context) return;

    const thickness = num(M.thickness.value, 0);
    if (thickness <= 0) {
      showError("ضخامت معتبر نیست");
      return;
    }

    const weightKg = calcWeight();
    if (weightKg <= 0) {
      showError("وزن معتبر نیست");
      return;
    }

    const pricePerKg =
      context.price_per_kg_by_thickness[String(thickness)] ?? null;

    if (!pricePerKg) {
      showError("قیمت ورق برای این ضخامت پیدا نشد");
      return;
    }

    currentLine.sheet_type = context.mode;
    currentLine.sheet_name = M.nameSelect.value || null;
    currentLine.thickness_mm = thickness;
    currentLine.weight_kg = weightKg;
    currentLine.price_per_kg = pricePerKg;
    currentLine.material_cost = Math.round(weightKg * pricePerKg);

    // پانچ
    if (M.punchEnable.checked) {
      currentLine.punch = {
        length_mm: num(M.punchLength.value, 0),
        lifts: Math.max(1, num(M.punchLifts.value, 1))
      };
    } else {
      currentLine.punch = null;
    }

    currentLine.calc_ok = true;
    currentLine.calc_error = null;

    window.dispatchEvent(
      new CustomEvent("sheet:saved", { detail: { line: currentLine } })
    );

    ModalManager.close("sheet");
  });

  // =====================================================
  // Register modal
  // =====================================================
  ModalManager.register("sheet", {
    root: M.root,
    backdrop: M.backdrop,
    closeBtns: [M.close, M.cancel],

    onOpen(payload) {
      clearError();
      currentLine = payload.line;
      context = payload.context;

      M.title.textContent = payload.title || "ورق";
      M.typeChip.textContent = context.mode;

      // نوع
      M.typeSelect.value = context.mode;

      // نام کالا (برای پلیت/لچکی)
      M.nameSelect.innerHTML = "";
      (context.names || []).forEach(n => {
        const opt = document.createElement("option");
        opt.value = n;
        opt.textContent = n;
        M.nameSelect.appendChild(opt);
      });

      // مقادیر قبلی
      M.thickness.value = currentLine.thickness_mm ?? "";
      M.width.value = currentLine.width_mm ?? "";
      M.height.value = currentLine.height_mm ?? "";
      M.weightManual.value = currentLine.weight_kg ?? "";

      if (currentLine.punch) {
        M.punchEnable.checked = true;
        M.punchLength.value = currentLine.punch.length_mm ?? "";
        M.punchLifts.value = currentLine.punch.lifts ?? 1;
      } else {
        M.punchEnable.checked = false;
        M.punchLength.value = "";
        M.punchLifts.value = 1;
      }

      preview();
      setTimeout(() => M.thickness.focus(), 50);
    },

    onClose() {
      currentLine = null;
      context = null;
    }
  });

})();
