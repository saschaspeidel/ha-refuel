/**
 * Create DOM nodes without a framework.
 *
 * Author: Sascha Speidel
 * Created: 2026-12-31
 */

/**
 * Create an element.
 *
 * Text always becomes a text node, so names and comments cannot inject HTML.
 *
 * @param {string} tag Tag name.
 * @param {object} [attributes] Attributes. Functions named on… become listeners,
 *   true sets an empty attribute, false, null and undefined are left out.
 * @param {...(Node|string|number|Array|null|undefined|false)} children
 */
export function h(tag, attributes = {}, ...children) {
  const element = document.createElement(tag);
  setAttributes(element, attributes);
  element.append(...cleanChildren(children));
  return element;
}

/** Create an SVG element. */
export function svg(tag, attributes = {}, ...children) {
  const element = document.createElementNS("http://www.w3.org/2000/svg", tag);
  setAttributes(element, attributes);
  element.append(...cleanChildren(children));
  return element;
}

/** Create an icon. ha-icon is part of Home Assistant and brings all mdi icons. */
export function icon(name) {
  return h("ha-icon", { icon: `mdi:${name}`, "aria-hidden": "true" });
}

/** Create a button that only shows an icon. */
export function iconButton(name, label, onclick, attributes = {}) {
  return h(
    "button",
    {
      type: "button",
      class: "icon-button",
      "aria-label": label,
      title: label,
      onclick,
      ...attributes,
    },
    icon(name),
  );
}

/** Open another page of Home Assistant without loading everything again. */
export function navigate(url, replace = false) {
  if (replace) {
    history.replaceState(history.state, "", url);
  } else {
    history.pushState(null, "", url);
  }
  window.dispatchEvent(new CustomEvent("location-changed", { detail: { replace } }));
}

function setAttributes(element, attributes) {
  for (const [name, value] of Object.entries(attributes)) {
    if (value === false || value === null || value === undefined) {
      continue;
    }
    if (typeof value === "function") {
      element.addEventListener(name.slice(2), value);
    } else {
      element.setAttribute(name, value === true ? "" : value);
    }
  }
}

function cleanChildren(children) {
  return children
    .flat(Infinity)
    .filter((child) => child !== null && child !== undefined && child !== false);
}
