// The entrance is progressive enhancement. The review controls are never gated.
(() => {
  const root = document.documentElement;
  const motion = window.matchMedia("(prefers-reduced-motion: reduce)");
  if (
    motion.matches ||
    location.hash ||
    new URLSearchParams(location.search).has("view")
  )
    return;

  let finished = false;
  let endTimer;
  const finish = () => {
    finished = true;
    root.removeAttribute("data-entrance");
    clearTimeout(endTimer);
  };
  root.dataset.entrance = "pending";
  // An image/font failure must never leave content waiting for an animation.
  endTimer = setTimeout(finish, 2400);
  document.addEventListener("pointerdown", finish, {
    once: true,
    capture: true,
  });
  document.addEventListener("focusin", finish, { once: true });
  document.addEventListener("keydown", finish, { once: true });
  window.addEventListener("scroll", finish, { once: true, passive: true });
  motion.addEventListener("change", finish, { once: true });

  document.addEventListener(
    "DOMContentLoaded",
    async () => {
      const photo = document.querySelector(".hero-photo");
      await Promise.race([
        Promise.allSettled([
          photo?.decode(),
          document.fonts.load("400 96px Instrument"),
          document.fonts.load("italic 400 96px Instrument"),
        ]),
        new Promise((resolve) => setTimeout(resolve, 600)),
      ]);
      if (finished) return;
      root.dataset.entrance = "active";
      clearTimeout(endTimer);
      endTimer = setTimeout(finish, 1800);
    },
    { once: true },
  );
})();
