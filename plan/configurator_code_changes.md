# Configurator code changes that remove whole classes of layout bugs

Found by the UI audit engine on Avinash Kota (2026-12-16). Settings-level fixes are already
done by the engine; these need a code change in convrse-products. Drafts only: no PR opened.

## 1. Packed button rows do not shrink on small screens (phone gaps)

File: `apps/web/inventory-selector-userinterface/src/lib/inventory/reference-chrome.ts`,
`referenceChromeWidgetPosition`.

The chrome anchors (`x`, `y`, `width` in px from a corner) are used as fixed screen pixels, while
the buttons themselves shrink with `--inv-w-scale`. On a phone held sideways (844x390) the
buttons are about a third of their size but the offsets are not, so the row opens up
(35 px gaps between the eye and fullscreen buttons on every page).

Change: multiply `rule.x`, `rule.y`, `rule.width`, `rule.height` by the same chrome scale the
widgets use before computing the position. One function, no data change.

## 2. A hidden button keeps its slot (the Floor-page gap)

Same file. Anchor offsets are stored per page, so when a button is hidden on one page (2D/3D
switch on a project without 2D plans) its neighbours do not move up. The engine now repacks the
saved offsets (`engine/fixes.py: pack_chrome_anchors`), but the same project breaks again the
moment someone turns a button on or off in Studio.

Change: pack each anchored row at render time from its visible members (sort by `x`, place
each after the previous one's width + gap). The saved `x` becomes an order, not a position.

## 3. Text becomes unreadable on laptops and phones

Widgets scale with `min(W/1920, H/1080)`. On a 1536x730 browser window that is 0.62, so the filter
panel's 9 px labels render at 5.8 px; on a phone 3.1 px. The audit reports this on every page.

Change: keep the panel scale, but clamp text to a minimum on-screen size (for example
`font-size: max(var(--size) * var(--inv-w-scale), 10px)`), or let panels scale less than the
picture (`chromeMaxScale` already exists for the compact chrome; a minimum is missing).

## 4. Studio keeps three copies of each widget and saves only some of them

`navigationFlow.steps[].components`, `showcaseConfig.widgets[page]` and
`showcaseConfig.widgetsByStepId[step]`. Floor and home pages read the third copy, Studio's save
merges only changed fields into it, so old values (variant "default") stay. Root cause of the
original Floor title-bar bug. The engine syncs the copies after every change
(`engine/fixes.py: sync_step_copies`).

Change: on save, write the full widget to `widgetsByStepId` (or derive it on read).

## 5. The floor mini-map is drawn on a canvas much bigger than the map

On the home page the mini-map's canvas is about 390x255 px on a laptop while the map is roughly
half that, so it reaches the screen edge and covers the Flat Details card in layout terms.
Change: size the canvas to the map's bounds.

## 6. Flow templates skip two parts of the layout

File: `services/domains/inventory-selector-service/src/control-plane/flow-templates/flow-templates.service.ts`.

`save` / `applyToProject` copy navigationFlow, widgets, polygonLabels and the hover cards, but not
`showcaseConfig.widgetsByStepId` (what the Floor and Home pages read) and not
`showcaseConfig.pocketNavigation` (packed button rows). Applying a template therefore brings back
the old Floor title bar / Back position and the button-row gap. The engine re-adds both after
applying (`engine/template.py apply`), but PMs applying a template in Studio get the broken layout.

Change: include both fields in the snapshot and in the apply `$set`.
