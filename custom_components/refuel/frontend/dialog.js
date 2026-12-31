/**
 * Common parts of the dialogs.
 *
 * Author: Sascha Speidel
 * Created: 2026-12-31
 */

import { h, iconButton } from "./dom.js";

/**
 * Open a modal dialog. It is removed from the page when it is closed.
 *
 * @param {Node} parent
 * @param {string} title
 * @param {(key: string) => string} t
 * @returns {{dialog: HTMLDialogElement, form: HTMLFormElement,
 *   setTitle: (title: string) => void}}
 */
export function openDialog(parent, title, t) {
  const heading = h("h2", {}, title);
  // The browser must not check anything, the messages are shown at the fields.
  const form = h("form", { novalidate: true });
  const dialog = h(
    "dialog",
    { "aria-label": title },
    h(
      "header",
      {},
      iconButton("close", t("close"), () => dialog.close()),
      heading,
    ),
    form,
  );
  dialog.addEventListener("close", () => dialog.remove());
  parent.append(dialog);
  dialog.showModal();
  return {
    dialog,
    form,
    setTitle: (text) => {
      heading.textContent = text;
      dialog.setAttribute("aria-label", text);
    },
  };
}

/** Create a labelled field with space for a hint and an error. */
export function createField(label, input, hint) {
  const hintNode = h("small", { hidden: !hint }, hint);
  const errorNode = h("small", { class: "error", role: "alert", hidden: true });
  const element = h("label", { class: "field" }, h("span", {}, label), input, hintNode, errorNode);
  const setText = (node, text) => {
    node.textContent = text ?? "";
    node.hidden = !text;
  };
  return {
    element,
    input,
    setHint: (text, isWarning = false) => {
      setText(hintNode, text);
      hintNode.classList.toggle("warning", isWarning);
    },
    setError: (text) => {
      setText(errorNode, text);
      input.setAttribute("aria-invalid", text ? "true" : "false");
    },
  };
}

/** Create an input for numbers that accepts comma and point. */
export function numberInput(value = "") {
  return h("input", { type: "text", inputmode: "decimal", autocomplete: "off", value });
}

/** Create a row of options of which one is active. */
export function createSegments(name, options, selected, onchange) {
  return h(
    "div",
    { class: "segments", role: "radiogroup" },
    options.map(([value, label]) =>
      h(
        "label",
        {},
        h("input", {
          type: "radio",
          name,
          value,
          checked: value === selected,
          onchange: () => onchange(value),
        }),
        h("span", {}, label),
      ),
    ),
  );
}

/** Create a button that has to be pressed twice. */
export function createConfirmButton(label, question, onconfirm, className = "danger") {
  let isArmed = false;
  const button = h(
    "button",
    {
      type: "button",
      class: className,
      onclick: () => {
        if (isArmed) {
          onconfirm();
          return;
        }
        isArmed = true;
        button.textContent = question;
      },
      onblur: () => {
        isArmed = false;
        button.textContent = label;
      },
    },
    label,
  );
  return button;
}

/** Return a readable text for an error of a websocket command or a request. */
export function describeError(error, t) {
  if (error?.code === "not_loaded") {
    return t("error_not_loaded");
  }
  if (error?.code === "not_found") {
    return t("error_not_found");
  }
  const message = error?.body?.message ?? error?.message ?? error?.error ?? String(error);
  return t("error", { message });
}
