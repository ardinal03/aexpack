(() => {
  'use strict';

  // Mobile navigation toggle
  const menuToggle = document.getElementById('menu-toggle');
  const navLinks = document.getElementById('nav-links');
  const siteHeader = document.querySelector('.site-header');

  if (menuToggle && navLinks) {
    const closeMenu = () => {
      navLinks.classList.remove('open');
      menuToggle.setAttribute('aria-expanded', 'false');
    };

    menuToggle.addEventListener('click', () => {
      const expanded = navLinks.classList.toggle('open');
      menuToggle.setAttribute('aria-expanded', expanded ? 'true' : 'false');
    });

    navLinks.querySelectorAll('a').forEach((link) => {
      link.addEventListener('click', closeMenu);
    });

    document.addEventListener('click', (event) => {
      if (navLinks.classList.contains('open') && siteHeader && !siteHeader.contains(event.target)) {
        closeMenu();
      }
    });

    document.addEventListener('keydown', (event) => {
      if (event.key === 'Escape' && navLinks.classList.contains('open')) {
        closeMenu();
        menuToggle.focus();
      }
    });

    const desktopMedia = window.matchMedia('(min-width: 721px)');
    if (desktopMedia.addEventListener) {
      desktopMedia.addEventListener('change', (e) => { if (e.matches) closeMenu(); });
    }
  }

  const prefersReducedMotion = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  const hasFinePointer = window.matchMedia('(hover: hover) and (pointer: fine)').matches;

  // Soft cursor spotlight
  const ambientCursor = document.getElementById('ambient-cursor');
  if (ambientCursor && !prefersReducedMotion && hasFinePointer) {
    let tx = 0, ty = 0, cx = 0, cy = 0, init = false, raf = null;
    const tick = () => {
      cx += (tx - cx) * 0.08;
      cy += (ty - cy) * 0.08;
      ambientCursor.style.setProperty('--cursor-x', `${cx.toFixed(1)}px`);
      ambientCursor.style.setProperty('--cursor-y', `${cy.toFixed(1)}px`);
      if (Math.abs(tx - cx) < 0.4 && Math.abs(ty - cy) < 0.4) { raf = null; return; }
      raf = window.requestAnimationFrame(tick);
    };
    window.addEventListener('pointermove', (e) => {
      tx = e.clientX; ty = e.clientY;
      if (!init) { cx = tx; cy = ty; init = true; }
      ambientCursor.classList.add('is-visible');
      if (raf === null) raf = window.requestAnimationFrame(tick);
    });
    const hide = () => ambientCursor.classList.remove('is-visible');
    document.documentElement.addEventListener('pointerleave', hide);
    window.addEventListener('blur', hide);
  }

  // Headline rotator ("Snap" <-> "disk")
  const rotator = document.getElementById('device-rotator');
  if (rotator && !prefersReducedMotion) {
    const items = Array.from(rotator.querySelectorAll('.rotator-item'));
    if (items.length >= 2) {
      let activeIndex = 0;
      let timer = null;
      const step = () => {
        const prev = items[activeIndex];
        const nextIndex = (activeIndex + 1) % items.length;
        const next = items[nextIndex];
        next.classList.remove('is-exiting');
        prev.classList.remove('is-active');
        prev.classList.add('is-exiting');
        prev.setAttribute('aria-hidden', 'true');
        next.classList.add('is-active');
        next.removeAttribute('aria-hidden');
        activeIndex = nextIndex;
        window.setTimeout(() => {
          prev.classList.add('no-transition');
          prev.classList.remove('is-exiting');
          void prev.offsetWidth;
          prev.classList.remove('no-transition');
        }, 560);
      };
      timer = window.setInterval(step, 3000);
      document.addEventListener('visibilitychange', () => {
        if (document.hidden) { window.clearInterval(timer); timer = null; }
        else if (!timer) { timer = window.setInterval(step, 3000); }
      });
    }
  }

  // Subtle 3D tilt on Hero cube emblem
  const heroStage = document.getElementById('hero-stage');
  if (heroStage && !prefersReducedMotion && hasFinePointer) {
    heroStage.addEventListener('pointermove', (e) => {
      const r = heroStage.getBoundingClientRect();
      if (!r.width || !r.height) return;
      const nx = (e.clientX - r.left) / r.width - 0.5;
      const ny = (e.clientY - r.top) / r.height - 0.5;
      heroStage.style.setProperty('--tilt-x', `${(-ny * 6).toFixed(2)}deg`);
      heroStage.style.setProperty('--tilt-y', `${(nx * 6).toFixed(2)}deg`);
    });
    heroStage.addEventListener('pointerleave', () => {
      heroStage.style.setProperty('--tilt-x', '0deg');
      heroStage.style.setProperty('--tilt-y', '0deg');
    });
  }

  // Interactive Storage Bloat Estimator
  const slSnap = document.getElementById('sl-snap');
  const slCache = document.getElementById('sl-cache');
  const slApt = document.getElementById('sl-apt');
  const slFlatpak = document.getElementById('sl-flatpak');

  const fmtGb = (gb) => (gb < 1 ? `${Math.round(gb * 1024)} MB` : `${gb.toFixed(1)} GB`);

  const updateEstimator = () => {
    if (!slSnap || !slCache || !slApt || !slFlatpak) return;
    const snapItems = Number(slSnap.value);
    const snapGb = snapItems * 0.15;
    const cacheGb = Number(slCache.value) / 10;
    const aptGb = Number(slApt.value) / 10;
    const flatpakGb = Number(slFlatpak.value) / 10;

    document.getElementById('val-snap').textContent = `${snapItems} items (~${fmtGb(snapGb)})`;
    document.getElementById('val-cache').textContent = fmtGb(cacheGb);
    document.getElementById('val-apt').textContent = fmtGb(aptGb);
    document.getElementById('val-flatpak').textContent = fmtGb(flatpakGb);

    const total = snapGb + cacheGb + aptGb + flatpakGb;
    document.getElementById('est-total').textContent = fmtGb(total);

    const overThreshold = total * 1024 >= 500;
    const estBadge = document.getElementById('est-badge');
    estBadge.textContent = overThreshold ? 'Above 500 MB threshold' : 'Disk looks tidy (< 500 MB)';
    estBadge.classList.toggle('is-clean', !overThreshold);

    const safeTotal = total > 0 ? total : 1;
    const pSnap = total > 0 ? Math.round((snapGb / safeTotal) * 100) : 0;
    const pCache = total > 0 ? Math.round((cacheGb / safeTotal) * 100) : 0;
    const pApt = total > 0 ? Math.round((aptGb / safeTotal) * 100) : 0;
    const pFlatpak = total > 0 ? Math.max(0, 100 - pSnap - pCache - pApt) : 0;

    document.getElementById('bar-snap').style.width = `${pSnap}%`;
    document.getElementById('bar-cache').style.width = `${pCache}%`;
    document.getElementById('bar-apt').style.width = `${pApt}%`;
    document.getElementById('bar-flatpak').style.width = `${pFlatpak}%`;

    document.getElementById('pct-snap').textContent = `${pSnap}%`;
    document.getElementById('pct-cache').textContent = `${pCache}%`;
    document.getElementById('pct-apt').textContent = `${pApt}%`;
    document.getElementById('pct-flatpak').textContent = `${pFlatpak}%`;
  };

  [slSnap, slCache, slApt, slFlatpak].forEach((el) => {
    if (el) el.addEventListener('input', updateEstimator);
  });
  updateEstimator();

  // Interactive 3-Node Maintenance Stage
  const STAGE_NODES = {
    audit: {
      kicker: 'ZERO-PROMPT AUDIT',
      title: 'Inspect Snap, APT, and Flatpak storage without asking for root',
      desc: 'Unprivileged read adapters inspect /run/snapd.socket, python3-apt, dpkg-query, and Flatpak runtimes at launch, rendering per-package GPU storage bars with zero Cairo overhead.',
      points: [
        'Splits Active Package, Obsolete Revisions, User Data, and System Data',
        'Tracks / and /home partitions, loop mounts, and held or broken APT states',
        'Includes global search (Ctrl+F), grid/list toggle, and EN/ID localization',
      ],
    },
    guard: {
      kicker: 'DRY-RUN GUARD',
      title: 'Every removal is simulated before a single system file changes',
      desc: 'APT actions run through live apt-get -s collateral checks, running Snap apps trigger warnings, and old kernel retention always protects your active and newest boot kernels.',
      points: [
        'Blocks any APT batch that tries to touch critical desktop or boot packages',
        'Retains running and newest Linux kernels automatically',
        'Shows clear previews of exact space and paths before you approve',
      ],
    },
    clean: {
      kicker: 'BATCHED CLEANUP',
      title: 'Trash-first user cleanup and one Polkit prompt for root items',
      desc: 'User orphan folders move safely to Trash via Gio.File.trash, while approved system cleanup runs in a single batched pkexec call with live streaming output logs.',
      points: [
        'Streams live snap, apt-get, and flatpak logs with elapsed timers',
        'Native Adw.SpinRow control for Snap system refresh.retain',
        'Saves lifetime reclaimed space history in history.json',
      ],
    },
  };

  const nodeBtns = Array.from(document.querySelectorAll('[data-stage-node]'));
  const dKicker = document.getElementById('stage-detail-kicker');
  const dTitle = document.getElementById('stage-detail-title');
  const dDesc = document.getElementById('stage-detail-desc');
  const dList = document.getElementById('stage-detail-highlights');

  nodeBtns.forEach((btn) => {
    btn.addEventListener('click', () => {
      const data = STAGE_NODES[btn.dataset.stageNode];
      if (!data) return;
      nodeBtns.forEach((b) => {
        const active = b === btn;
        b.classList.toggle('is-selected', active);
        b.setAttribute('aria-selected', active ? 'true' : 'false');
      });
      if (dKicker) dKicker.textContent = data.kicker;
      if (dTitle) dTitle.textContent = data.title;
      if (dDesc) dDesc.textContent = data.desc;
      if (dList) dList.innerHTML = data.points.map((p) => `<li>${p}</li>`).join('');
    });
  });

  // CLI Tabs + Copy
  const cliTabs = Array.from(document.querySelectorAll('.cli-tab'));
  const cliPanels = Array.from(document.querySelectorAll('.cli-code'));
  const copyBtn = document.getElementById('copy-active-code');

  cliTabs.forEach((tab) => {
    tab.addEventListener('click', () => {
      const target = tab.dataset.tab;
      cliTabs.forEach((t) => {
        const active = t === tab;
        t.classList.toggle('is-active', active);
        t.setAttribute('aria-selected', active ? 'true' : 'false');
      });
      cliPanels.forEach((p) => p.classList.toggle('is-active', p.id === `panel-${target}`));
    });
  });

  if (copyBtn) {
    copyBtn.addEventListener('click', async () => {
      const activePanel = document.querySelector('.cli-code.is-active');
      if (!activePanel) return;
      try {
        await navigator.clipboard.writeText(activePanel.textContent.trim());
        copyBtn.textContent = 'Copied';
        window.setTimeout(() => { copyBtn.textContent = 'Copy'; }, 1600);
      } catch (_err) {
        copyBtn.textContent = 'Select text';
      }
    });
  }

  // Floating Dock Visibility
  const heroSection = document.querySelector('.hero');
  const footerSection = document.getElementById('site-footer');
  const floatingDock = document.getElementById('floating-dock');

  if (floatingDock && 'IntersectionObserver' in window && (heroSection || footerSection)) {
    let heroVisible = Boolean(heroSection);
    let footerVisible = false;

    const syncDock = () => {
      const visible = !heroVisible && !footerVisible;
      floatingDock.classList.toggle('is-visible', visible);
      floatingDock.setAttribute('aria-hidden', visible ? 'false' : 'true');
      floatingDock.inert = !visible;
    };

    const dockObserver = new IntersectionObserver(
      (entries) => {
        entries.forEach((entry) => {
          if (entry.target === heroSection) heroVisible = entry.isIntersecting;
          else if (entry.target === footerSection) footerVisible = entry.isIntersecting;
        });
        syncDock();
      },
      { threshold: 0.08 }
    );

    if (heroSection) dockObserver.observe(heroSection);
    if (footerSection) dockObserver.observe(footerSection);
  }

  // Navbar Scroll-Spy
  if (navLinks && 'IntersectionObserver' in window) {
    const sections = Array.from(document.querySelectorAll('main section[id]'));
    const navAnchors = Array.from(navLinks.querySelectorAll('a[href^="#"]'));
    if (sections.length && navAnchors.length) {
      const spy = new IntersectionObserver(
        (entries) => {
          entries.forEach((entry) => {
            if (!entry.isIntersecting) return;
            const id = `#${entry.target.id}`;
            navAnchors.forEach((a) => a.classList.toggle('active', a.getAttribute('href') === id));
          });
        },
        { rootMargin: '-35% 0px -55% 0px' }
      );
      sections.forEach((s) => spy.observe(s));
    }
  }

  // Gradual Scroll Fade Reveal & Soft Viewport Bottom Fade
  const revealEls = Array.from(document.querySelectorAll('[data-reveal]'));
  const bottomFade = document.getElementById('viewport-bottom-fade');

  if (revealEls.length && !prefersReducedMotion) {
    document.documentElement.classList.add('js-reveal');
  }

  if (revealEls.length || bottomFade) {
    let scrollRaf = null;

    const updateScrollFade = () => {
      scrollRaf = null;
      const vh = window.innerHeight || 800;
      const docHeight = document.documentElement.scrollHeight;
      const atBottom = window.scrollY + vh >= docHeight - 24;
      const canScroll = docHeight > vh + 32;

      if (bottomFade) {
        bottomFade.classList.toggle('is-hidden', !canScroll || atBottom);
      }

      if (!prefersReducedMotion && revealEls.length) {
        const startY = vh * 0.98;
        const endY = vh * 0.64;
        const span = Math.max(1, startY - endY);
        revealEls.forEach((el) => {
          if (atBottom) {
            el.style.setProperty('--reveal', '1');
            return;
          }
          const rect = el.getBoundingClientRect();
          const raw = Math.max(0, Math.min(1, (startY - rect.top) / span));
          const eased = raw * raw * (3 - 2 * raw);
          el.style.setProperty('--reveal', eased.toFixed(3));
        });
      }
    };

    const onScroll = () => {
      if (scrollRaf === null) scrollRaf = window.requestAnimationFrame(updateScrollFade);
    };

    updateScrollFade();
    window.addEventListener('scroll', onScroll, { passive: true });
    window.addEventListener('resize', onScroll, { passive: true });
  }
})();
