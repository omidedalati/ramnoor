// static/js/numfmt.js
// Lightweight numeric input formatter:
// - Persian/Arabic digits -> Latin digits
// - Adds thousands separators (comma) while typing
// - Normalizes values (removes commas) on form submit
(function () {
  const DIGIT_MAP = {
    "۰": "0", "۱": "1", "۲": "2", "۳": "3", "۴": "4", "۵": "5", "۶": "6", "۷": "7", "۸": "8", "۹": "9",
    "٠": "0", "١": "1", "٢": "2", "٣": "3", "٤": "4", "٥": "5", "٦": "6", "٧": "7", "٨": "8", "٩": "9",
  };

  function toLatinDigits(str) {
    return String(str || "").replace(/[۰-۹٠-٩]/g, (d) => DIGIT_MAP[d] || d);
  }

  function sanitizeNumericString(raw, { allowDecimal = true, allowNegative = false } = {}) {
    let s = toLatinDigits(raw).replace(/,/g, "").trim();
    if (!s) return "";
    let out = "";
    let hasDot = false;
    let hasSign = false;
    for (let i = 0; i < s.length; i++) {
      const ch = s[i];
      if (ch >= "0" && ch <= "9") {
        out += ch;
        continue;
      }
      if (allowDecimal && ch === "." && !hasDot) {
        out += ".";
        hasDot = true;
        continue;
      }
      if (allowNegative && ch === "-" && !hasSign && out.length === 0) {
        out += "-";
        hasSign = true;
      }
    }
    return out;
  }

  function addCommas(numStr) {
    const s = String(numStr || "");
    if (!s) return "";

    // keep sign separate (if any)
    const neg = s.startsWith("-") ? "-" : "";
    const body = neg ? s.slice(1) : s;

    const endsWithDot = body.endsWith(".");
    const parts = body.split(".");
    let intPart = parts[0] || "";
    const decPart = parts.length > 1 ? (parts[1] || "") : "";

    intPart = intPart.replace(/\B(?=(\d{3})+(?!\d))/g, ",");
    if (endsWithDot) return `${neg}${intPart}.`;
    return decPart !== "" ? `${neg}${intPart}.${decPart}` : `${neg}${intPart}`;
  }

  function _inferAllowDecimal(el) {
    const im = String(el.getAttribute("inputmode") || "").toLowerCase();
    if (im === "numeric") return false;
    if (im === "decimal") return true;
    // fallback: infer from step
    const step = String(el.getAttribute("step") || "");
    return step.includes(".");
  }

  function shouldFormat(el) {
    if (!(el instanceof HTMLInputElement)) return false;
    if (el.disabled || el.readOnly) return false;

    const t = String(el.type || "").toLowerCase();
    if (t === "password" || t === "email" || t === "url") return false;
    if (el.getAttribute("data-numfmt") === "0") return false;

    const im = String(el.getAttribute("inputmode") || "").toLowerCase();
    if (el.classList.contains("price-input")) return true;
    if (el.getAttribute("data-numfmt") === "1") return true;
    return im === "decimal" || im === "numeric";
  }

  function upgradeNumberInputs(root) {
    const scope = root || document;
    scope.querySelectorAll('input[type="number"][data-numfmt="1"]').forEach((el) => {
      try {
        el.setAttribute("data-numfmt-orig-type", "number");
        el.type = "text";
      } catch (_) {
        // ignore
      }
      if (!el.getAttribute("inputmode")) {
        el.setAttribute("inputmode", _inferAllowDecimal(el) ? "decimal" : "numeric");
      }
    });
  }

  function formatInput(el) {
    if (!shouldFormat(el)) return;
    if (el.type === "number") return; // can't display commas in number inputs

    const allowDecimal = _inferAllowDecimal(el);
    const allowNegative = el.getAttribute("data-numfmt-negative") === "1";
    const cleaned = sanitizeNumericString(el.value, { allowDecimal, allowNegative });
    const formatted = addCommas(cleaned);
    if (el.value !== formatted) el.value = formatted;
  }

  function normalizeForSubmit(formEl) {
    if (!(formEl instanceof HTMLFormElement)) return;

    formEl.querySelectorAll("input").forEach((el) => {
      if (!shouldFormat(el)) return;

      const allowDecimal = _inferAllowDecimal(el);
      const allowNegative = el.getAttribute("data-numfmt-negative") === "1";
      const cleaned = sanitizeNumericString(el.value, { allowDecimal, allowNegative });
      el.value = cleaned;
    });
  }

  // Expose minimal helpers (optional use in inline scripts)
  try {
    window.NumFmt = {
      toLatinDigits,
      sanitizeNumericString,
      addCommas,
      parse(raw, d = 0, opts = {}) {
        const cleaned = sanitizeNumericString(raw, opts);
        const n = Number(cleaned);
        return Number.isFinite(n) ? n : d;
      },
    };
  } catch (_) {
    // ignore
  }

  // Boot
  document.addEventListener("DOMContentLoaded", () => {
    upgradeNumberInputs(document);
    document.querySelectorAll("input").forEach((el) => {
      if (shouldFormat(el)) formatInput(el);
    });
  });

  // Format on any input (works for dynamically generated inputs too)
  document.addEventListener(
    "input",
    (e) => {
      const el = e.target;
      if (!(el instanceof HTMLInputElement)) return;
      if (el.type === "number" && el.getAttribute("data-numfmt") === "1") {
        // dynamic: upgrade on the fly
        upgradeNumberInputs(el.closest("form") || document);
      }
      if (!shouldFormat(el)) return;
      formatInput(el);
    },
    true,
  );

  // Ensure server receives clean numbers
  document.addEventListener(
    "submit",
    (e) => {
      normalizeForSubmit(e.target);
    },
    true,
  );
})();
