/**
 * Dialog that sets the picture of a vehicle.
 *
 * Author: Sascha Speidel
 * Created: 2026-12-31
 */

import { describeError, openDialog } from "./dialog.js";
import { h, icon } from "./dom.js";

// Sharp enough for the preview on a phone, and only some 50 kB per vehicle.
const MAX_SIZE = 640;
const QUALITY = 0.8;

/**
 * @param {object} context Common tools of the page: root, t, pictures, callWS.
 * @param {object} vehicle
 */
export function openPictureDialog(context, vehicle) {
  const { t } = context;
  const { dialog, form } = openDialog(context.root, `${vehicle.name}: ${t("picture")}`, t);
  const current = context.pictures.get(vehicle.picture_hash);
  let picture = null;

  const preview = h("img", { class: "preview", alt: "", src: current, hidden: !current });
  const message = h("p", { class: "error", role: "alert", hidden: true });
  const saveButton = h(
    "button",
    { type: "submit", class: "primary", disabled: true },
    t("save"),
  );
  const showError = (text) => {
    message.textContent = text ?? "";
    message.hidden = !text;
  };
  const input = h("input", {
    type: "file",
    accept: "image/*",
    "aria-label": t("picture_choose"),
    onchange: async () => {
      const [file] = input.files;
      if (!file) {
        return;
      }
      showError(null);
      saveButton.disabled = true;
      try {
        picture = await scaleDown(file);
      } catch {
        showError(t("picture_invalid"));
        return;
      }
      preview.src = picture;
      preview.hidden = false;
      saveButton.disabled = false;
    },
  });

  /** Save the picture, or delete it with null. */
  async function save(value) {
    showError(null);
    try {
      await context.callWS({
        type: "refuel/picture/set",
        vehicle_id: vehicle.vehicle_id,
        picture: value,
      });
      dialog.close();
    } catch (error) {
      showError(describeError(error, t));
    }
  }

  form.addEventListener("submit", (event) => {
    event.preventDefault();
    // Without the start of the data URL.
    save(picture.split(",")[1]);
  });
  form.append(
    preview,
    h(
      "span",
      { class: "file" },
      icon("image-plus"),
      h("span", {}, t("picture_choose")),
      input,
    ),
    h("small", {}, t("picture_note")),
    message,
    h(
      "footer",
      {},
      current &&
        h("button", { type: "button", class: "danger", onclick: () => save(null) }, t("remove")),
      saveButton,
    ),
  );
}

/**
 * Return a small JPEG as data URL.
 *
 * Drawing it again also removes the metadata of the photo, such as the location.
 */
async function scaleDown(file) {
  const url = URL.createObjectURL(file);
  try {
    const image = new Image();
    image.src = url;
    await image.decode();
    const scale = Math.min(1, MAX_SIZE / Math.max(image.naturalWidth, image.naturalHeight));
    const canvas = document.createElement("canvas");
    canvas.width = Math.round(image.naturalWidth * scale);
    canvas.height = Math.round(image.naturalHeight * scale);
    const drawing = canvas.getContext("2d");
    // JPEG has no transparency, it would become black.
    drawing.fillStyle = "#fff";
    drawing.fillRect(0, 0, canvas.width, canvas.height);
    drawing.drawImage(image, 0, 0, canvas.width, canvas.height);
    return canvas.toDataURL("image/jpeg", QUALITY);
  } finally {
    URL.revokeObjectURL(url);
  }
}
