# Configurator API: what the engine uses (read from convrse-products main, 16 Dec 2026)

Base: `https://inventory-studio.staging.convrse.ai/api/configurator` (cookie auth, `withCredentials`).

| Job | Call |
|---|---|
| New project | `POST /projects` |
| Safe test copy | `POST /projects/:slug/duplicate` |
| Back up everything | `GET /projects/:slug/config-full` |
| Homes from CSV | `POST /projects/:slug/inventory/csv` (multipart) |
| Whole inventory doc | `PUT /projects/:slug/inventory` (replaces it: never send a partial body) |
| Widget / showcase sections | `PATCH /projects/:slug/inventory/showcase` (section merge) |
| Aerial | `PUT /projects/:slug/inventory/aerial` |
| Figma import | `POST /projects/:slug/inventory/figma-import` |
| Navigation flow | `PUT /projects/:slug/inventory/navigation-flow` |
| Theme | `PUT /projects/:slug/theme-config` |
| Draft vs live | `GET /projects/:slug/publish-status` (returns the draft hash) |
| Publish to staging | `POST /projects/:slug/relaunch {remark, expectedDraftHash}` |
| Undo a publish | `GET /projects/:slug/versions`, then `.../versions/:v/rollback-preview`, then `.../rollback` |
| NEVER | `POST /projects/:slug/launch`, `DELETE /projects/:slug/inventory`, production hosts |

Hiding a part of a widget: `styleOverrides.parts.<part>.hidden = true`.

Floor and Unit pages read `showcaseConfig.widgetsByStepId[stepId]`
(`stepWidgetsMeta` in the visitor app). Studio only patches the fields that changed there.
