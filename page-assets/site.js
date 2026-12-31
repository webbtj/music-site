(() => {
  const dataEl = document.getElementById("page-data");
  const pageData = dataEl ? JSON.parse(dataEl.textContent) : { releases: {}, icons: {}, labels: {}, order: [] };
  const RELEASES = pageData.releases || {};
  const ICONS = pageData.icons || {};
  const LABELS = pageData.labels || {};
  const ORDER = pageData.order || [];
  const IS_PAPER = document.body.classList.contains("theme-paper");
  const ACCENT = (pageData.accent || "b8b8c0").replace("#", "");
  const BGCOL = IS_PAPER ? "f5f5f2" : "131317";

  // Drawer
  const menuBtn = document.querySelector(".menu-btn");
  const drawer = document.querySelector(".drawer");
  const drawerBg = document.querySelector(".drawer-backdrop");
  const drawerClose = document.querySelector(".drawer-close");

  function setDrawer(open) {
    if (!drawer) return;
    drawer.classList.toggle("open", open);
    drawerBg.classList.toggle("open", open);
    drawer.setAttribute("aria-hidden", open ? "false" : "true");
    if (menuBtn) menuBtn.setAttribute("aria-expanded", open ? "true" : "false");
    if (open && drawerClose) drawerClose.focus();
    else if (!open && menuBtn) menuBtn.focus();
  }

  if (menuBtn) menuBtn.addEventListener("click", () => setDrawer(true));
  if (drawerClose) drawerClose.addEventListener("click", () => setDrawer(false));
  if (drawerBg) drawerBg.addEventListener("click", () => setDrawer(false));

  // Filter chips (grid layout)
  const chips = document.querySelectorAll(".filter-chip");
  const gridItems = document.querySelectorAll(".release-grid [data-kind]");
  chips.forEach((chip) => {
    chip.addEventListener("click", () => {
      chips.forEach((c) => c.classList.remove("active"));
      chip.classList.add("active");
      const filter = chip.dataset.filter;
      gridItems.forEach((item) => {
        const show = filter === "all" || item.dataset.kind === filter;
        item.classList.toggle("hidden", !show);
      });
    });
  });

  // Orbit layout + dynamic SVG tethers + subtle pointer parallax
  const stage = document.querySelector(".orbit-stage");
  if (stage && !stage.classList.contains("solo")) {
    const svg = stage.querySelector(".orbit-lines");
    const hub = stage.querySelector(".orbit-hub");
    const sats = Array.from(stage.querySelectorAll(".orbit-sat"));
    const reduced = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    const isDesktop = () => window.matchMedia("(min-width: 761px)").matches;
    let pointerX = 0;
    let pointerY = 0;

    const lines = sats.map(() => {
      const line = document.createElementNS("http://www.w3.org/2000/svg", "line");
      svg.appendChild(line);
      return line;
    });

    let chosenLayout = null;

    function rayBoxDist(rad, hw, hh) {
      const c = Math.abs(Math.cos(rad));
      const s = Math.abs(Math.sin(rad));
      const tx = c > 1e-6 ? hw / c : 1e9;
      const ty = s > 1e-6 ? hh / s : 1e9;
      return Math.min(tx, ty);
    }

    function rectsOverlap(a, b, pad) {
      return !(a.r + pad < b.l || a.l - pad > b.r || a.b + pad < b.t || a.t - pad > b.b);
    }

    function circularDist(a, b) {
      const d = Math.abs(a - b) % 360;
      return Math.min(d, 360 - d);
    }

    function measureOrbitBoxes(stageRect) {
      const hubRect = hub.getBoundingClientRect();
      const hubW = hubRect.width || 240;
      const hubH = hubRect.height || 290;
      const satSizes = sats.map((el) => {
        const r = el.getBoundingClientRect();
        return { w: r.width || 130, h: r.height || 175 };
      });
      return { W: stageRect.width, H: stageRect.height, hubW, hubH, satSizes };
    }

    function tryPos(angleDeg, extra, boxes, satSize, margin) {
      const cx = boxes.W / 2;
      const cy = boxes.H / 2;
      const rad = (angleDeg * Math.PI) / 180;
      const maxRx = Math.max(1, cx - satSize.w / 2 - 12);
      const maxRy = Math.max(1, cy - satSize.h / 2 - 12);
      const minR =
        rayBoxDist(rad, boxes.hubW / 2, boxes.hubH / 2) +
        rayBoxDist(rad, satSize.w / 2, satSize.h / 2) +
        margin;
      const maxR = rayBoxDist(rad, maxRx, maxRy);
      if (maxR < minR) return null;
      const r = minR + extra * (maxR - minR);
      return { x: cx + Math.cos(rad) * r, y: cy + Math.sin(rad) * r };
    }

    function toRect(pos, satSize) {
      return {
        l: pos.x - satSize.w / 2,
        r: pos.x + satSize.w / 2,
        t: pos.y - satSize.h / 2,
        b: pos.y + satSize.h / 2,
      };
    }

    function chooseRandomLayout(boxes) {
      const count = sats.length;
      const cx = boxes.W / 2;
      const cy = boxes.H / 2;
      const hubRect = {
        l: cx - boxes.hubW / 2,
        r: cx + boxes.hubW / 2,
        t: cy - boxes.hubH / 2,
        b: cy + boxes.hubH / 2,
      };
      const margin = 26;

      if (count === 2) {
        const valid0 = [];
        for (let deg = 0; deg < 360; deg += 5) {
          if (tryPos(deg, 0, boxes, boxes.satSizes[0], margin)) valid0.push(deg);
        }
        const valid1 = [];
        for (let deg = 0; deg < 360; deg += 5) {
          if (tryPos(deg, 0, boxes, boxes.satSizes[1], margin)) valid1.push(deg);
        }
        for (let attempt = 0; attempt < 80; attempt++) {
          if (!valid0.length || !valid1.length) break;
          const a0 = valid0[Math.floor(Math.random() * valid0.length)];
          const peers = valid1.filter((deg) => {
            const d = circularDist(deg, a0);
            return d >= 75 && d <= 155;
          });
          if (!peers.length) continue;
          const a1 = peers[Math.floor(Math.random() * peers.length)];
          const e0 = 0.1 + Math.random() * 0.45;
          const e1 = 0.1 + Math.random() * 0.45;
          const p0 = tryPos(a0, e0, boxes, boxes.satSizes[0], margin);
          const p1 = tryPos(a1, e1, boxes, boxes.satSizes[1], margin);
          if (!p0 || !p1) continue;
          const r0 = toRect(p0, boxes.satSizes[0]);
          const r1 = toRect(p1, boxes.satSizes[1]);
          if (
            !rectsOverlap(hubRect, r0, 10) &&
            !rectsOverlap(hubRect, r1, 10) &&
            !rectsOverlap(r0, r1, 18)
          ) {
            return [{ angle: a0, extra: e0 }, { angle: a1, extra: e1 }];
          }
        }
        return [{ angle: 180, extra: 0.25 }, { angle: 0, extra: 0.25 }];
      }

      if (count === 3 || count === 4) {
        const base = Math.random() * 360;
        for (let attempt = 0; attempt < 40; attempt++) {
          const picked = [];
          const rects = [];
          let ok = true;
          for (let i = 0; i < count; i++) {
            const angle = (base + (360 / count) * i + (Math.random() * 32 - 16) + 360) % 360;
            const extra = 0.12 + Math.random() * 0.42;
            const p = tryPos(angle, extra, boxes, boxes.satSizes[i], margin);
            if (!p) { ok = false; break; }
            const rc = toRect(p, boxes.satSizes[i]);
            if (rectsOverlap(hubRect, rc, 8) || rects.some((prev) => rectsOverlap(prev, rc, 14))) {
              ok = false;
              break;
            }
            picked.push({ angle, extra });
            rects.push(rc);
          }
          if (ok) return picked;
        }
        return sats.map((_, i) => ({ angle: (base + (360 / count) * i) % 360, extra: 0.25 }));
      }

      return null;
    }

    function placeDesktop() {
      const count = sats.length;
      if (!isDesktop()) {
        sats.forEach((el) => {
          el.style.left = "";
          el.style.top = "";
          el.style.transform = "";
        });
        return;
      }

      if (count >= 5 || count === 1) {
        const startDeg = -90;
        sats.forEach((el, idx) => {
          const angleDeg = startDeg + (360 / count) * idx;
          const rad = (angleDeg * Math.PI) / 180;
          const rx = 36;
          const ry = 35;
          const jitterX = count >= 4 ? (idx % 2 === 0 ? 1.5 : -1.5) : 0;
          const jitterY = count >= 4 ? (idx % 2 === 0 ? -1.2 : 1.4) : 0;
          const x = 50 + Math.cos(rad) * rx + jitterX;
          const y = 50 + Math.sin(rad) * ry + jitterY;
          el.dataset.bx = String(x);
          el.dataset.by = String(y);
          el.dataset.depth = String(0.6 + (idx % 3) * 0.35);
          el.style.left = `${x}%`;
          el.style.top = `${y}%`;
        });
        return;
      }

      const stageRect = stage.getBoundingClientRect();
      if (!stageRect.width || !stageRect.height) return;
      const boxes = measureOrbitBoxes(stageRect);
      if (!chosenLayout || chosenLayout.length !== count) {
        chosenLayout = chooseRandomLayout(boxes);
      }

      sats.forEach((el, idx) => {
        const spec = chosenLayout[idx];
        const pos =
          tryPos(spec.angle, spec.extra, boxes, boxes.satSizes[idx], 26) ||
          tryPos(spec.angle, 0, boxes, boxes.satSizes[idx], 12);
        const cx = boxes.W / 2;
        const cy = boxes.H / 2;
        const px = pos
          ? pos.x
          : cx + Math.cos((spec.angle * Math.PI) / 180) * Math.max(1, cx - boxes.satSizes[idx].w / 2 - 12);
        const py = pos
          ? pos.y
          : cy + Math.sin((spec.angle * Math.PI) / 180) * Math.max(1, cy - boxes.satSizes[idx].h / 2 - 12);
        const xPct = (px / boxes.W) * 100;
        const yPct = (py / boxes.H) * 100;
        el.dataset.bx = String(xPct);
        el.dataset.by = String(yPct);
        el.dataset.depth = String(0.6 + (idx % 3) * 0.35);
        el.style.left = `${xPct.toFixed(2)}%`;
        el.style.top = `${yPct.toFixed(2)}%`;
      });
    }

    function updateLines() {
      const rect = stage.getBoundingClientRect();
      if (!rect.width || !rect.height) return;
      svg.setAttribute("viewBox", `0 0 ${rect.width} ${rect.height}`);
      const hArt = hub.querySelector(".sleeve-art-wrap").getBoundingClientRect();
      const hx = hArt.left + hArt.width / 2 - rect.left;
      const hy = hArt.top + hArt.height / 2 - rect.top;

      sats.forEach((sat, i) => {
        const sArt = sat.querySelector(".sleeve-art-wrap").getBoundingClientRect();
        const sx = sArt.left + sArt.width / 2 - rect.left;
        const sy = sArt.top + sArt.height / 2 - rect.top;
        lines[i].setAttribute("x1", hx.toFixed(1));
        lines[i].setAttribute("y1", hy.toFixed(1));
        lines[i].setAttribute("x2", sx.toFixed(1));
        lines[i].setAttribute("y2", sy.toFixed(1));
      });
    }

    function tick() {
      if (isDesktop() && !reduced) {
        sats.forEach((sat) => {
          const d = parseFloat(sat.dataset.depth || "0.8");
          const px = pointerX * 12 * d;
          const py = pointerY * 10 * d;
          sat.style.transform = `translate(calc(-50% + ${px.toFixed(1)}px), calc(-50% + ${py.toFixed(1)}px))`;
        });
      }
      updateLines();
      if (!document.hidden && !reduced) {
        requestAnimationFrame(tick);
      }
    }

    window.addEventListener("pointermove", (e) => {
      if (!isDesktop() || reduced) return;
      pointerX = (e.clientX / window.innerWidth) * 2 - 1;
      pointerY = (e.clientY / window.innerHeight) * 2 - 1;
    }, { passive: true });

    window.addEventListener("resize", () => {
      placeDesktop();
      updateLines();
    });

    placeDesktop();
    updateLines();
    window.addEventListener("load", () => {
      placeDesktop();
      updateLines();
    }, { once: true });
    if (!reduced) {
      requestAnimationFrame(tick);
      document.addEventListener("visibilitychange", () => {
        if (!document.hidden) requestAnimationFrame(tick);
      });
    }
  }

  // Modal + lazy Bandcamp player + deep linking
  const modalBg = document.getElementById("release-modal");
  const mTitle = modalBg ? modalBg.querySelector(".modal-title") : null;
  const mSub = modalBg ? modalBg.querySelector(".modal-sub") : null;
  const mPlayer = modalBg ? modalBg.querySelector(".modal-player") : null;
  const mLinks = modalBg ? modalBg.querySelector(".modal-links") : null;
  const mClose = modalBg ? modalBg.querySelector(".modal-close") : null;
  const mCopy = modalBg ? modalBg.querySelector(".copy-link-btn") : null;
  let lastTrigger = null;
  let activeKey = "";

  function openRelease(key, triggerEl) {
    const rel = RELEASES[key];
    if (!rel || !modalBg) return;
    activeKey = key;
    lastTrigger = triggerEl || document.activeElement;

    mTitle.textContent = rel.title || key;
    const parts = [];
    if (rel.year) parts.push(rel.year);
    if (rel.release_type) parts.push(rel.release_type);
    mSub.textContent = parts.join(" · ");

    mPlayer.innerHTML = "";
    if (rel.embed_type && rel.embed_id) {
      const isAlbum = rel.embed_type === "album" && (rel.track_count || 0) > 1;
      const height = isAlbum ? 400 : 120;
      const tracklistParam = isAlbum ? "tracklist=true/artwork=small/" : "tracklist=false/artwork=small/";
      const src = `https://bandcamp.com/EmbeddedPlayer/${rel.embed_type}=${rel.embed_id}/size=large/bgcol=${BGCOL}/linkcol=${ACCENT}/${tracklistParam}transparent=true/#`;
      const iframe = document.createElement("iframe");
      iframe.src = src;
      iframe.height = String(height);
      iframe.title = `${rel.title} player`;
      iframe.loading = "lazy";
      iframe.seamless = true;
      mPlayer.appendChild(iframe);
    } else if (rel.cover) {
      const img = document.createElement("img");
      img.src = rel.cover;
      img.alt = rel.title;
      img.className = "modal-art-fallback";
      mPlayer.appendChild(img);
    }

    mLinks.innerHTML = "";
    ORDER.forEach((plat) => {
      const url = rel.links && rel.links[plat];
      if (!url) return;
      const a = document.createElement("a");
      a.className = "plat-btn";
      a.href = url;
      a.target = "_blank";
      a.rel = "noopener noreferrer";
      a.innerHTML = `${ICONS[plat] || ""}<span>${LABELS[plat] || plat}</span>`;
      mLinks.appendChild(a);
    });

    if (mCopy) mCopy.textContent = "Copy link";
    modalBg.classList.add("open");
    modalBg.setAttribute("aria-hidden", "false");
    history.replaceState(null, "", `#${encodeURIComponent(key)}`);
    if (mClose) mClose.focus();
  }

  function closeModal() {
    if (!modalBg || !modalBg.classList.contains("open")) return;
    modalBg.classList.remove("open");
    modalBg.setAttribute("aria-hidden", "true");
    mPlayer.innerHTML = "";
    activeKey = "";
    if (window.location.hash) {
      history.replaceState(null, "", window.location.pathname + window.location.search);
    }
    if (lastTrigger && typeof lastTrigger.focus === "function") lastTrigger.focus();
  }

  document.querySelectorAll("[data-release]").forEach((btn) => {
    btn.addEventListener("click", () => openRelease(btn.dataset.release, btn));
  });

  if (mClose) mClose.addEventListener("click", closeModal);
  if (modalBg) {
    modalBg.addEventListener("click", (e) => {
      if (e.target === modalBg) closeModal();
    });
  }

  if (mCopy) {
    mCopy.addEventListener("click", async () => {
      if (!activeKey) return;
      const shareUrl = `${window.location.origin}${window.location.pathname}#${encodeURIComponent(activeKey)}`;
      try {
        await navigator.clipboard.writeText(shareUrl);
        mCopy.textContent = "Copied";
      } catch {
        mCopy.textContent = shareUrl;
      }
    });
  }

  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape") {
      if (modalBg && modalBg.classList.contains("open")) closeModal();
      else if (drawer && drawer.classList.contains("open")) setDrawer(false);
    }
  });

  // Auto-open release from deep link hash
  const initialHash = decodeURIComponent((window.location.hash || "").replace(/^#/, ""));
  if (initialHash && RELEASES[initialHash]) {
    openRelease(initialHash);
  }
})();
