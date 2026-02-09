/* static/user/laser.js */
(function () {
  "use strict";

  // =====================================================
  // Config
  // =====================================================
  const DEFAULT_DENSITY = 7.9; // g/cm3 – فقط برای همسانی مفهومی
  const EPS = 1e-9;

  // =====================================================
  // Helpers
  // =====================================================
  function num(x, d) {
    const n = Number(x);
    return Number.isFinite(n) ? n : (d === undefined ? 0 : d);
  }

  function round(x) {
    return Math.round(x || 0);
  }

  function keyThickness(t) {
    return String(Math.round(num(t, 0) * 1000) / 1000);
  }

  // =====================================================
  // Core: Laser pricing table
  // =====================================================
  function buildLaserPriceMap(laserDatasetRows) {
    const map = {};
    (laserDatasetRows || []).forEach(row => {
      const th = num(
        row.thickness_mm ??
        row.thickness ??
        row["ضخامت"],
        null
      );
      if (!th || th <= 0) return;

      const costPerMm = num(
        row.cost_per_mm ??
        row["cost_per_mm"] ??
        row["هزینه_برش_میلیمتر"],
        null
      );

      const costPerLift = num(
        row.cost_per_lift ??
        row["cost_per_lift"] ??
        row["هزینه_لیفت"],
        0
      );

      if (costPerMm === null) return;

      map[keyThickness(th)] = {
        thickness_mm: th,
        cost_per_mm: costPerMm,
        cost_per_lift: costPerLift
      };
    });
    return map;
  }

  function findLaserPrice(map, thicknessMm) {
    if (!map) return null;
    const k = keyThickness(thicknessMm);
    if (map[k]) return map[k];

    // fallback: نزدیک‌ترین ضخامت پایین‌تر
    let best = null;
    Object.keys(map).forEach(kk => {
      const t = map[kk].thickness_mm;
      if (t <= thicknessMm + EPS) {
        if (!best || t > best.thickness_mm) best = map[kk];
      }
    });
    return best;
  }

  // =====================================================
  // Geometry helpers
  // =====================================================
  function circlePerimeter(diameterMm) {
    return Math.PI * num(diameterMm, 0);
  }

  function ringPerimeters(odMm, idMm) {
    return {
      outer: circlePerimeter(odMm),
      inner: circlePerimeter(idMm)
    };
  }

  // =====================================================
  // Ring laser calculation
  // =====================================================
  function calcRingLaser(params) {
    /*
      params = {
        rings: [
          { od_mm, id_mm, qty_sets }
        ],
        thickness_mm,
        laserPriceMap
      }
    */

    let totalMm = 0;
    let totalLifts = 0;

    params.rings.forEach((r, idx) => {
      const qty = num(r.qty_sets, 1);

      // قانون شما:
      // اگر رینگ پشت‌سرهم باشد، lift یکی است
      if (idx === 0) totalLifts += 1;

      const per = ringPerimeters(r.od_mm, r.id_mm);

      // اگر رینگ بعدی تبدیل جدید باشد:
      // بیرون قبلاً خورده → فقط inner
      if (idx > 0) {
        totalMm += per.inner * qty;
      } else {
        totalMm += (per.outer + per.inner) * qty;
      }
    });

    const laserRow = findLaserPrice(params.laserPriceMap, params.thickness_mm);
    if (!laserRow) {
      return {
        ok: false,
        reason: "NO_LASER_PRICE",
        length_mm: round(totalMm),
        lifts: totalLifts,
        cost: 0
      };
    }

    const cost =
      totalMm * laserRow.cost_per_mm +
      totalLifts * laserRow.cost_per_lift;

    return {
      ok: true,
      thickness_mm: laserRow.thickness_mm,
      cost_per_mm: laserRow.cost_per_mm,
      cost_per_lift: laserRow.cost_per_lift,
      length_mm: round(totalMm),
      lifts: totalLifts,
      cost: round(cost)
    };
  }

  // =====================================================
  // Plate / Lachaki laser
  // =====================================================
  function calcSheetLaser(params) {
    /*
      params = {
        items: [
          { perimeter_mm, qty }
        ],
        thickness_mm,
        laserPriceMap
      }
    */

    let totalMm = 0;
    let lifts = 0;

    params.items.forEach(it => {
      const q = num(it.qty, 1);
      totalMm += num(it.perimeter_mm, 0) * q;
      lifts += 1; // هر قطعه یک lift
    });

    const laserRow = findLaserPrice(params.laserPriceMap, params.thickness_mm);
    if (!laserRow) {
      return {
        ok: false,
        reason: "NO_LASER_PRICE",
        length_mm: round(totalMm),
        lifts,
        cost: 0
      };
    }

    const cost =
      totalMm * laserRow.cost_per_mm +
      lifts * laserRow.cost_per_lift;

    return {
      ok: true,
      thickness_mm: laserRow.thickness_mm,
      cost_per_mm: laserRow.cost_per_mm,
      cost_per_lift: laserRow.cost_per_lift,
      length_mm: round(totalMm),
      lifts,
      cost: round(cost)
    };
  }

  // =====================================================
  // Punch laser (manual input)
  // =====================================================
  function calcPunchLaser(params) {
    /*
      params = {
        cut_length_mm,
        lifts,
        thickness_mm,
        laserPriceMap
      }
    */

    const laserRow = findLaserPrice(params.laserPriceMap, params.thickness_mm);
    if (!laserRow) {
      return {
        ok: false,
        reason: "NO_LASER_PRICE",
        length_mm: round(params.cut_length_mm),
        lifts: params.lifts,
        cost: 0
      };
    }

    const cost =
      num(params.cut_length_mm, 0) * laserRow.cost_per_mm +
      num(params.lifts, 0) * laserRow.cost_per_lift;

    return {
      ok: true,
      thickness_mm: laserRow.thickness_mm,
      cost_per_mm: laserRow.cost_per_mm,
      cost_per_lift: laserRow.cost_per_lift,
      length_mm: round(params.cut_length_mm),
      lifts: num(params.lifts, 0),
      cost: round(cost)
    };
  }

  // =====================================================
  // Public API
  // =====================================================
  window.LaserCalc = {
    buildPriceMap: buildLaserPriceMap,
    calcRing: calcRingLaser,
    calcSheet: calcSheetLaser,
    calcPunch: calcPunchLaser
  };

})();
