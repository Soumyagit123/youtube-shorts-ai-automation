---
name: world-class-ui-design
description: Anti-AI-slop UI design system rules for building real, human-crafted pro creator & developer SaaS interfaces (Linear, Vercel, Frame.io, Stripe aesthetic).
---

# World-Class Pro SaaS UI Design Rules (Zero AI Slop)

Follow these strict rules whenever designing or editing frontend UI in this project:

1. **Zero Raw Emojis in Production UI**: Never use emojis (`🎬`, `⚙`, `🔒`, `🚀`, `💾`, `📊`, etc.) as interface icons. Always use crisp `15px–16px` monochrome `1.5px`-stroke SVG icons.
2. **Zero Decorative Neon Gradients or Ambient Blobs**: Never use multi-color radial background glows, neon box-shadows, or pink-to-purple gradient buttons. Use flat, tactile neutral surfaces (`#0a0a0b`, `#111113`, `#18181b`) with crisp `1px` hairline borders (`#222226`).
3. **Restrained Color Discipline**: 95% of the interface is neutral monochrome (zinc/slate). Primary CTAs are crisp high-contrast white (`#fafafa` bg, `#09090b` text) in dark mode or `#09090b` in light mode. Reserve semantic colors (Red `#ef4444`, Emerald `#22c55e`, Amber `#f59e0b`) strictly for 6px status dots, live indicators, or destructive actions.
4. **No Cards-Inside-Cards Clutter**: Use clean `1px` hairline dividers (`border-bottom`) inside a single container rather than nesting bordered boxes inside bordered boxes.
5. **Typography & Alignment**: Use `Inter` for UI copy and `JetBrains Mono` for logs/keys/metrics. Prefer sentence case over ALL-CAPS shouting. Keep generous whitespace and consistent `4px/8px` spacing rhythm.
