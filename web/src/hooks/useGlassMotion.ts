import { useEffect } from "react";

// 统一监听门户内外的交互。只移动高光，不改变实际点击区域或接管默认事件。
const surfaces = ".codex-composer,.travel-sidebar,.codex-topbar,.ant-btn,.sidebar-plan-row,.ant-tabs-tab,summary";

export function useGlassMotion(session: string | null, stage?: string) {
  useEffect(() => {
    const motion = matchMedia("(prefers-reduced-motion: reduce)");
    let current: HTMLElement | null = null;
    let frame = 0;
    function clear() {
      cancelAnimationFrame(frame);
      current?.style.removeProperty("--shine-x");
      current?.style.removeProperty("--shine-y");
      current = null;
    }
    function illuminate(event: PointerEvent) {
      if (motion.matches || event.pointerType === "touch") return;
      const target = event.target instanceof Element ? event.target.closest<HTMLElement>(surfaces) : null;
      if (target !== current) clear();
      if (!target) return;
      current = target;
      // 每帧至多测量一个表面，长行程滚动时不遍历所有按钮。
      cancelAnimationFrame(frame);
      frame = requestAnimationFrame(() => {
        const rect = target.getBoundingClientRect();
        target.style.setProperty("--shine-x", `${event.clientX - rect.left}px`);
        target.style.setProperty("--shine-y", `${event.clientY - rect.top}px`);
      });
    }
    // 触屏没有悬停状态。释放时做一次短回弹，取消滑动或拖动不会触发 click。
    function rebound(event: MouseEvent) {
      if (motion.matches || !(event.target instanceof Element)) return;
      const control = event.target.closest("button:not(:disabled),summary,.ant-segmented-item,.ant-tabs-tab");
      if (!control) return;
      control.animate?.([
        { scale: ".965 .95", filter: "brightness(1.1)" },
        { scale: "1.017 1.025", filter: "brightness(1.03)", offset: .48 },
        { scale: "1", filter: "brightness(1)" }
      ], { duration: 310, easing: "ease-out" });
    }
    document.addEventListener("click", rebound, true);
    document.addEventListener("pointermove", illuminate, { passive: true });
    document.addEventListener("pointerleave", clear);
    motion.addEventListener("change", clear);
    return () => {
      document.removeEventListener("click", rebound, true);
      clear();
      document.removeEventListener("pointermove", illuminate);
      document.removeEventListener("pointerleave", clear);
      motion.removeEventListener("change", clear);
    };
  }, []);

  useEffect(() => {
    // 不用 key 重建页面，避免阶段变化时丢失输入焦点和折叠状态。
    if (matchMedia("(prefers-reduced-motion: reduce)").matches) return;
    const stream = document.querySelector(".conversation-stream");
    const transition = stream?.animate?.([
      { opacity: .45, transform: "translateY(10px)" },
      { opacity: 1, transform: "translateY(0)" }
    ], { duration: 380, easing: "cubic-bezier(.18,.8,.24,1)" });
    return () => transition?.cancel();
  }, [session, stage]);
}
