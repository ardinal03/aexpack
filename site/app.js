const slSnap = document.getElementById("sl-snap");
const slCache = document.getElementById("sl-cache");
const slApt = document.getElementById("sl-apt");
const slFlatpak = document.getElementById("sl-flatpak");

const valSnap = document.getElementById("val-snap");
const valCache = document.getElementById("val-cache");
const valApt = document.getElementById("val-apt");
const valFlatpak = document.getElementById("val-flatpak");

const estTotal = document.getElementById("est-total");
const estBadge = document.getElementById("est-badge");

const barSnap = document.getElementById("bar-snap");
const barCache = document.getElementById("bar-cache");
const barApt = document.getElementById("bar-apt");
const barFlatpak = document.getElementById("bar-flatpak");

const pctSnap = document.getElementById("pct-snap");
const pctCache = document.getElementById("pct-cache");
const pctApt = document.getElementById("pct-apt");
const pctFlatpak = document.getElementById("pct-flatpak");

function fmtGb(gb) {
  if (gb < 1) return `${Math.round(gb * 1024)} MB`;
  return `${gb.toFixed(1)} GB`;
}

function updateEstimator() {
  const snapItems = Number(slSnap.value);
  const snapGb = snapItems * 0.15;
  const cacheGb = Number(slCache.value) / 10;
  const aptGb = Number(slApt.value) / 10;
  const flatpakGb = Number(slFlatpak.value) / 10;

  valSnap.textContent = `${snapItems} items (~${fmtGb(snapGb)})`;
  valCache.textContent = fmtGb(cacheGb);
  valApt.textContent = fmtGb(aptGb);
  valFlatpak.textContent = fmtGb(flatpakGb);

  const total = snapGb + cacheGb + aptGb + flatpakGb;
  estTotal.textContent = fmtGb(total);

  const overThreshold = total * 1024 >= 500;
  estBadge.textContent = overThreshold
    ? "Above 500 MB Alert Threshold"
    : "Disk Looking Tidy (< 500 MB)";
  estBadge.classList.toggle("is-clean", !overThreshold);

  const safeTotal = total > 0 ? total : 1;
  const pSnap = total > 0 ? Math.round((snapGb / safeTotal) * 100) : 0;
  const pCache = total > 0 ? Math.round((cacheGb / safeTotal) * 100) : 0;
  const pApt = total > 0 ? Math.round((aptGb / safeTotal) * 100) : 0;
  const pFlatpak = total > 0 ? Math.max(0, 100 - pSnap - pCache - pApt) : 0;

  barSnap.style.width = `${pSnap}%`;
  barCache.style.width = `${pCache}%`;
  barApt.style.width = `${pApt}%`;
  barFlatpak.style.width = `${pFlatpak}%`;

  pctSnap.textContent = `${pSnap}%`;
  pctCache.textContent = `${pCache}%`;
  pctApt.textContent = `${pApt}%`;
  pctFlatpak.textContent = `${pFlatpak}%`;
}

[slSnap, slCache, slApt, slFlatpak].forEach((el) => {
  if (el) el.addEventListener("input", updateEstimator);
});
updateEstimator();

document.querySelectorAll(".copy-btn").forEach((btn) => {
  btn.addEventListener("click", async () => {
    const target = document.getElementById(btn.dataset.copyTarget);
    if (!target) return;
    try {
      await navigator.clipboard.writeText(target.textContent);
      btn.textContent = "Copied";
      setTimeout(() => { btn.textContent = "Copy"; }, 1600);
    } catch {
      btn.textContent = "Select";
    }
  });
});

const menuToggle = document.getElementById("menu-toggle");
const navLinks = document.getElementById("nav-links");
if (menuToggle && navLinks) {
  menuToggle.addEventListener("click", () => {
    const open = navLinks.classList.toggle("open");
    menuToggle.setAttribute("aria-expanded", String(open));
  });
  navLinks.querySelectorAll("a").forEach((a) => {
    a.addEventListener("click", () => {
      navLinks.classList.remove("open");
      menuToggle.setAttribute("aria-expanded", "false");
    });
  });
}

// AEXDeck-style smooth ambient cursor spotlight & scroll reveal
const prefersReduced = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
const finePointer = window.matchMedia("(hover: hover) and (pointer: fine)").matches;
const ambientCursor = document.getElementById("ambient-cursor");
if (ambientCursor && !prefersReduced && finePointer) {
  let tx = 0, ty = 0, cx = 0, cy = 0, init = false, raf = null;
  const tick = () => {
    cx += (tx - cx) * 0.08;
    cy += (ty - cy) * 0.08;
    ambientCursor.style.setProperty("--cursor-x", `${cx.toFixed(1)}px`);
    ambientCursor.style.setProperty("--cursor-y", `${cy.toFixed(1)}px`);
    if (Math.abs(tx - cx) < 0.4 && Math.abs(ty - cy) < 0.4) { raf = null; return; }
    raf = requestAnimationFrame(tick);
  };
  window.addEventListener("pointermove", (e) => {
    tx = e.clientX; ty = e.clientY;
    if (!init) { cx = tx; cy = ty; init = true; }
    ambientCursor.classList.add("is-visible");
    if (!raf) raf = requestAnimationFrame(tick);
  });
  document.documentElement.addEventListener("pointerleave", () => ambientCursor.classList.remove("is-visible"));
}
const reveals = document.querySelectorAll("[data-reveal]");
if (reveals.length) {
  if (prefersReduced || !("IntersectionObserver" in window)) {
    reveals.forEach((el) => el.classList.add("is-visible"));
  } else {
    const io = new IntersectionObserver((entries) => {
      entries.forEach((en) => { if (en.isIntersecting) { en.target.classList.add("is-visible"); io.unobserve(en.target); } });
    }, { threshold: 0.12 });
    reveals.forEach((el) => io.observe(el));
  }
}
