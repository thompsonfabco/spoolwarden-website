# Spoolwarden interactive demo — implementation handoff

## Scope
Public static /demo/ with a shared simulated spool lifecycle, homepage compact player and indexable text. No backend, credentials, tracking, external libraries, or real printer actions. Match existing site. All data is illustrative; optional modules and compatibility matter. Do not imply planned roadmap features are shipping.

## State
SW-0042, orange PLA, 1000 g net, 200 g tare, $19.99, Dry Box A, H2D AMS slot 2. Stages: Acquire, Identify (review AI output), Register (confirm built-in inventory), Tag, Store, Prepare (generate/sync preset), Load (map slot), Print, Track (720 g), Low (120 g), Empty (0 g), Retire (archive history; discard/recycle as locally appropriate). Deterministic stage snapshots; going backward rewinds simulation. No real writes.

## UX
SVG scene with changing props and visible filament thickness, play/pause, next/previous, restart, keyboard-accessible stage buttons, progress, reduced-motion defaults to manual, no autoplay on load. Homepage compact player plus static list. Demo tabs: overview, lifecycle, inventory (search/filter/detail), printers (sample slot mapping), analytics (consumption/cost), devices, AI intake (review/confirm), slicer sync (generate/sync), enterprise (role/audit examples). Actions affect sample state only; explicit simulation label. Mobile single column.

## Acceptance
12 stages, final empty and archived, consistent grams and proportional cost, accessible controls, deep links, no network requests by demo, existing homepage untouched except additive section/navigation, sitemap canonical, no production claims. Test playback, rewind, manual steps, search/filter, actions, reduced motion, mobile, deployed URL. Browser testing and deployment verification must be reported separately from source checks.
