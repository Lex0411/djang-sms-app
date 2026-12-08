// Live character counter, SMS segment counter and message preview.
// Mirrors sms_segments() in sms_app/forms.py so users see the same numbers the server uses.
(function () {
  const textarea = document.getElementById("id_message");
  if (!textarea) return;

  const maxLength = parseInt(textarea.dataset.maxLength, 10);
  const counter = document.getElementById("char-counter");
  const charCount = document.getElementById("char-count");
  const segmentCount = document.getElementById("segment-count");
  const encodingEl = document.getElementById("encoding");
  const previewWrap = document.getElementById("preview-wrap");
  const preview = document.getElementById("preview");
  const form = document.getElementById("sms-form");
  const sendBtn = document.getElementById("send-btn");

  const GSM7_BASIC = "@£$¥èéùìòÇ\nØø\rÅåΔ_ΦΓΛΩΠΨΣΘΞÆæßÉ !\"#¤%&'()*+,-./0123456789:;<=>?" +
    "¡ABCDEFGHIJKLMNOPQRSTUVWXYZÄÖÑÜ§¿abcdefghijklmnopqrstuvwxyzäöñüà";
  const GSM7_EXTENDED = "^{}\\[~]|€\f";

  function isGsm7(text) {
    for (const ch of text) {
      if (!GSM7_BASIC.includes(ch) && !GSM7_EXTENDED.includes(ch)) return false;
    }
    return true;
  }

  function segments(text) {
    if (!text) return { count: 0, encoding: "GSM-7" };
    let length, single, multi, encoding;
    if (isGsm7(text)) {
      length = 0;
      for (const ch of text) length += GSM7_EXTENDED.includes(ch) ? 2 : 1;
      single = 160; multi = 153; encoding = "GSM-7";
    } else {
      length = text.length; // UTF-16 code units, same as the server
      single = 70; multi = 67; encoding = "Unicode";
    }
    return { count: length <= single ? 1 : Math.ceil(length / multi), encoding };
  }

  function update() {
    const text = textarea.value;
    const length = text.length;
    const seg = segments(text.trim());

    charCount.textContent = length;
    segmentCount.textContent = seg.count;
    encodingEl.textContent = seg.encoding;

    counter.classList.toggle("at-limit", length >= maxLength);
    counter.classList.toggle("near-limit", length >= maxLength * 0.9 && length < maxLength);

    if (text.trim()) {
      preview.textContent = text;
      previewWrap.classList.remove("d-none");
    } else {
      previewWrap.classList.add("d-none");
    }
  }

  textarea.addEventListener("input", update);
  update();

  // Prevent double submissions while the request is being sent.
  form.addEventListener("submit", function () {
    sendBtn.disabled = true;
    sendBtn.innerHTML = '<span class="spinner-border spinner-border-sm me-1"></span> Sending...';
  });
})();
