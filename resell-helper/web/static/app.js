// [조사 시작] 버튼: 백그라운드 작업을 시작하고 진행 상황을 받아온다.
(function () {
  const box = document.getElementById("survey");
  if (!box) return;
  const btn = document.getElementById("start-btn");
  const prog = document.getElementById("progress");
  const bar = prog.querySelector(".bar span");
  const msg = document.getElementById("progress-msg");

  function show(s) {
    prog.classList.remove("hidden");
    const pct = s.total ? Math.round((100 * s.current) / s.total) : 0;
    bar.style.width = pct + "%";
    msg.textContent = `${s.message} (${pct}%)`;
  }

  async function poll() {
    const r = await fetch("/api/survey", { credentials: "same-origin" });
    if (r.status === 401) return location.assign("/login");
    const s = await r.json();
    show(s);
    if (s.running) setTimeout(poll, 1500);
    else location.reload();
  }

  btn.addEventListener("click", async () => {
    btn.disabled = true;
    btn.textContent = "조사 중…";
    const r = await fetch("/api/survey", { method: "POST", credentials: "same-origin" });
    if (r.status === 401) return location.assign("/login");
    show((await r.json()).state);
    setTimeout(poll, 1000);
  });

  if (box.dataset.running === "true") poll();
})();

// [복사] 버튼: 폰(http 접속)에서도 되도록 clipboard API가 없으면 선택 후 execCommand
document.querySelectorAll("button.copy").forEach((b) => {
  b.addEventListener("click", async () => {
    const el = document.getElementById(b.dataset.target);
    const old = b.textContent;
    try {
      if (navigator.clipboard && window.isSecureContext) await navigator.clipboard.writeText(el.value);
      else { el.select(); document.execCommand("copy"); }
      b.textContent = "복사됨";
    } catch { b.textContent = "직접 복사하세요"; el.select(); }
    setTimeout(() => (b.textContent = old), 1500);
  });
});
