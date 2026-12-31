/**
 * Styles of the page. The colors come from the theme of Home Assistant.
 *
 * Author: Sascha Speidel
 * Created: 2026-12-31
 */

export const STYLES = `
:host {
  --refuel-series: #257de0;
  --refuel-inset-top: var(--safe-area-inset-top, 0px);
  --refuel-inset-bottom: var(--safe-area-inset-bottom, 0px);
  --refuel-inset-left: var(--safe-area-content-inset-left, var(--safe-area-inset-left, 0px));
  --refuel-inset-right: var(--safe-area-content-inset-right, var(--safe-area-inset-right, 0px));
  display: block;
  min-height: 100vh;
  color: var(--primary-text-color);
  background: var(--primary-background-color);
  font-family: var(--ha-font-family-body, Roboto, system-ui, sans-serif);
  font-size: 16px;
  line-height: 1.4;
}
:host([dark]) {
  --refuel-series: #338ced;
  color-scheme: dark;
}
* { box-sizing: border-box; }
[hidden] { display: none !important; }
h1, h2, p, dl, dd, ul, fieldset { margin: 0; padding: 0; border: 0; }
h1 { flex: 1; font-size: 20px; font-weight: 400; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
h2 { font-size: 16px; font-weight: 500; }
small, .secondary { color: var(--secondary-text-color); font-size: 14px; }
.error, small.error { color: var(--error-color); }
small.warning { color: var(--primary-text-color); font-weight: 500; }
small.warning::before { content: "⚠ "; }
:focus-visible { outline: 2px solid var(--primary-color); outline-offset: 2px; }

/* Header */
.toolbar {
  position: sticky;
  top: 0;
  z-index: 2;
  padding: var(--refuel-inset-top) var(--refuel-inset-right) 0 var(--refuel-inset-left);
  color: var(--app-header-text-color, var(--primary-text-color));
  background: var(--app-header-background-color, var(--card-background-color));
}
.bar { display: flex; align-items: center; gap: 4px; min-height: 56px; padding: 0 8px; }
.bar h1:first-child { padding-left: 8px; }
nav { display: flex; padding: 0 8px; overflow-x: auto; scrollbar-width: none; border-bottom: 1px solid var(--divider-color); }
nav a {
  padding: 12px 16px;
  color: inherit;
  text-decoration: none;
  border-bottom: 2px solid transparent;
  opacity: 0.8;
}
nav a[aria-current] { border-color: currentColor; opacity: 1; font-weight: 500; }

/* Content */
main {
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  gap: 16px;
  max-width: 1000px;
  margin: 0 auto;
  padding: 16px calc(16px + var(--refuel-inset-right)) calc(96px + var(--refuel-inset-bottom)) calc(16px + var(--refuel-inset-left));
}
.card {
  background: var(--ha-card-background, var(--card-background-color));
  border: 1px solid var(--ha-card-border-color, var(--divider-color));
  border-radius: var(--ha-card-border-radius, 12px);
}
.grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(min(100%, 320px), 1fr)); gap: 12px; }
.charts { grid-template-columns: repeat(auto-fill, minmax(min(100%, 420px), 1fr)); }
.empty { padding: 32px 16px; text-align: center; color: var(--secondary-text-color); }
.section { margin: 8px 0 -8px; color: var(--secondary-text-color); font-size: 14px; }
.summary { color: var(--secondary-text-color); }
.actions { display: flex; flex-wrap: wrap; gap: 8px; }
details .grid { margin-top: 12px; }
summary { min-height: 44px; display: list-item; align-content: center; cursor: pointer; color: var(--secondary-text-color); }

/* Buttons */
button { font: inherit; color: inherit; cursor: pointer; }
button:disabled { opacity: 0.5; cursor: default; }
.actions button, footer button {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 8px;
  min-height: 44px;
  padding: 0 16px;
  background: none;
  border: 1px solid var(--divider-color);
  border-radius: 22px;
}
footer .primary { color: var(--text-primary-color, #fff); background: var(--primary-color); border-color: transparent; }
footer .danger { color: var(--error-color); margin-right: auto; }
.icon-button {
  display: inline-flex;
  flex: none;
  align-items: center;
  justify-content: center;
  width: 44px;
  height: 44px;
  padding: 0;
  background: none;
  border: 0;
  border-radius: 50%;
}
.filled { color: var(--text-primary-color, #fff); background: var(--primary-color); }
.floating {
  position: fixed;
  right: calc(16px + var(--refuel-inset-right));
  bottom: calc(16px + var(--refuel-inset-bottom));
  width: 56px;
  height: 56px;
  box-shadow: 0 3px 8px rgba(0, 0, 0, 0.35);
}
@media (hover: hover) {
  .icon-button:hover, .actions button:hover, .entry:hover, footer button:hover { filter: brightness(1.15); }
  .entry:hover, .vehicle:hover { background: color-mix(in srgb, var(--primary-text-color) 5%, var(--card-background-color)); }
}

/* Vehicles */
.vehicle { display: flex; align-items: center; padding-right: 12px; }
.vehicle a { display: grid; flex: 1; gap: 2px; min-width: 0; padding: 16px; color: inherit; text-decoration: none; }
.vehicle img { flex: none; width: 72px; height: 72px; margin-left: 12px; object-fit: cover; border-radius: 8px; }
.preview { width: 100%; max-height: 320px; object-fit: contain; border-radius: 10px; }
.vehicle h2 { overflow-wrap: anywhere; }
.facts { display: flex; flex-wrap: wrap; gap: 0 16px; margin-top: 4px; }

/* Entries */
.list { overflow: hidden; }
.entry {
  display: flex;
  align-items: center;
  gap: 12px;
  width: 100%;
  padding: 10px 16px;
  text-align: left;
  background: none;
  border: 0;
}
.entry + .entry { border-top: 1px solid var(--divider-color); }
.entry:focus-visible { outline-offset: -2px; }
.entry ha-icon { color: var(--secondary-text-color); }
.main, .side { display: grid; }
.main { flex: 1; min-width: 0; overflow-wrap: anywhere; }
.call { color: var(--primary-color); font-weight: 500; }
.due { color: var(--error-color); font-weight: 500; }
.soon { font-weight: 500; }
.side { justify-items: end; font-variant-numeric: tabular-nums; white-space: nowrap; }

/* Figures */
.price { font-weight: 500; }
div.entry { cursor: default; }
.tiles { display: grid; grid-template-columns: repeat(auto-fill, minmax(140px, 1fr)); gap: 16px; padding: 16px; }
.tiles dt { color: var(--secondary-text-color); font-size: 14px; }
.tiles dd { font-size: 20px; font-weight: 500; }
.period { display: flex; align-items: center; gap: 12px; }

/* Charts */
.chart-card { padding: 4px 12px 12px; }
.chart-card header { display: flex; align-items: center; min-height: 44px; }
.chart-card h2 { flex: 1; }
.chart-card p { color: var(--secondary-text-color); font-size: 14px; padding-bottom: 8px; }
.chart { position: relative; min-height: 200px; }
svg { display: block; touch-action: pan-y; }
svg text { fill: var(--secondary-text-color); font-size: 12px; font-variant-numeric: tabular-nums; }
.grid-line { stroke: var(--divider-color); }
.baseline { stroke: var(--secondary-text-color); stroke-opacity: 0.6; }
.crosshair { stroke: var(--secondary-text-color); }
.column { fill: var(--refuel-series); }
.column.active { filter: brightness(1.25); }
.line { fill: none; stroke: var(--refuel-series); stroke-width: 2; stroke-linejoin: round; stroke-linecap: round; }
.dot { fill: var(--refuel-series); stroke: var(--card-background-color); stroke-width: 2; }
.dot.on-demand:not(.active) { visibility: hidden; }
.dot.active { r: 6px; }
.tooltip {
  position: absolute;
  top: 0;
  display: grid;
  padding: 6px 10px;
  font-size: 14px;
  white-space: nowrap;
  text-align: center;
  pointer-events: none;
  transform: translateX(-50%);
  background: var(--card-background-color);
  border: 1px solid var(--divider-color);
  border-radius: 8px;
  box-shadow: 0 2px 6px rgba(0, 0, 0, 0.3);
}
.tooltip span { color: var(--secondary-text-color); }
table { width: 100%; border-collapse: collapse; font-size: 14px; }
th { color: var(--secondary-text-color); font-weight: 400; text-align: left; }
th, td { padding: 6px 0; border-bottom: 1px solid var(--divider-color); }
th:last-child, td:last-child { text-align: right; font-variant-numeric: tabular-nums; }

.comparison { padding: 4px 16px; overflow-x: auto; }
.comparison :is(th, td) { padding: 8px 0 8px 8px; text-align: right; vertical-align: top; font-variant-numeric: tabular-nums; }
.comparison thead th { vertical-align: bottom; }
.comparison td { white-space: nowrap; }
.comparison th:first-child { padding-left: 0; text-align: left; }
.comparison tbody th { color: inherit; font-weight: 500; }
.comparison tbody tr:last-child > * { border-bottom: 0; }

/* Dialogs */
dialog {
  width: min(560px, 100vw);
  max-width: none;
  max-height: calc(100dvh - 48px);
  padding: 0;
  overflow: auto;
  overscroll-behavior: contain;
  color: var(--primary-text-color);
  background: var(--ha-dialog-surface-background, var(--card-background-color));
  border: 0;
  border-radius: 20px;
}
dialog::backdrop { background: rgba(0, 0, 0, 0.6); }
dialog > header {
  position: sticky;
  top: 0;
  z-index: 1;
  display: flex;
  align-items: center;
  gap: 4px;
  padding: 8px;
  background: inherit;
}
dialog h2 { font-size: 18px; overflow-wrap: anywhere; }
form { display: grid; grid-template-columns: minmax(0, 1fr); gap: 16px; padding: 8px 20px 0; }
form ul { padding-left: 20px; }
form p { overflow-wrap: anywhere; }
.columns { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 16px; }
.field, fieldset { display: grid; gap: 4px; align-content: start; min-width: 0; }
fieldset { gap: 12px; }
legend, .field > span:first-child { padding: 0; color: var(--secondary-text-color); font-size: 14px; }
legend { margin-bottom: 4px; }
/* 16 px keep iPhones from zooming into the field. */
input[type="text"], input[type="date"], select {
  width: 100%;
  min-width: 0;
  height: 48px;
  padding: 0 12px;
  font: inherit;
  font-size: 16px;
  color: inherit;
  background: var(--input-fill-color, var(--secondary-background-color));
  border: 1px solid var(--divider-color);
  border-radius: 10px;
  -webkit-appearance: none;
  appearance: none;
}
.period select { flex: 1; max-width: 240px; }
select { -webkit-appearance: auto; appearance: auto; }
option { color: var(--primary-text-color); background: var(--card-background-color); }
[aria-invalid="true"], [aria-invalid="true"] input { border-color: var(--error-color) !important; }
input[type="checkbox"], input[type="radio"] { width: 22px; height: 22px; margin: 0; accent-color: var(--primary-color); }
.segments { display: grid; grid-auto-flow: column; grid-auto-columns: 1fr; gap: 4px; padding: 4px; background: var(--secondary-background-color); border-radius: 12px; }
.segments label { position: relative; }
.segments input { position: absolute; inset: 0; width: 100%; height: 100%; opacity: 0; cursor: pointer; }
.segments span { display: grid; place-items: center; min-height: 40px; padding: 0 4px; text-align: center; font-size: 15px; border-radius: 9px; }
.segments :checked + span { color: var(--text-primary-color, #fff); background: var(--primary-color); }
.segments :focus-visible + span { outline: 2px solid var(--primary-text-color); }
.options { display: grid; }
.options label { display: flex; align-items: center; gap: 12px; min-height: 44px; overflow-wrap: anywhere; }
.options input { flex: none; }
.file { position: relative; display: flex; align-items: center; gap: 12px; min-height: 56px; padding: 0 16px; border: 1px dashed var(--secondary-text-color); border-radius: 10px; overflow-wrap: anywhere; }
.file input { position: absolute; inset: 0; width: 100%; opacity: 0; cursor: pointer; }
.file:focus-within { outline: 2px solid var(--primary-color); }
form footer {
  position: sticky;
  bottom: 0;
  display: flex;
  justify-content: flex-end;
  gap: 8px;
  margin: 0 -20px;
  padding: 12px 20px;
  background: var(--ha-dialog-surface-background, var(--card-background-color));
}
/* On phones all tabs fit side by side, and dialogs open within reach of the thumb. */
@media (max-width: 600px) {
  nav a { padding: 12px; }
  dialog { margin: auto 0 0; border-radius: 20px 20px 0 0; }
  form footer { padding-bottom: calc(12px + var(--refuel-inset-bottom)); }
}
@media (forced-colors: active) {
  .segments :checked + span { outline: 2px solid; }
}
`;
