"use strict";
const form = document.querySelector("form");
const {privacy, commercial, own, partner, consent} = form.elements;
const post = form.querySelector("button");
function update() {
  const disclose = commercial.checked;
  document.querySelector("#brands").hidden = !disclose;
  if (!disclose) own.checked = partner.checked = false;
  const allowed = ["PUBLIC_TO_EVERYONE", "MUTUAL_FOLLOW_FRIENDS"];
  partner.disabled = Boolean(privacy.value) && !allowed.includes(privacy.value);
  for (const option of privacy.options) {
    option.disabled = !option.value || (partner.checked && !allowed.includes(option.value));
  }
  document.querySelector("#policy").hidden = !partner.checked;
  document.querySelector("#disclosure").textContent = partner.checked
    ? "This video will be labeled Paid partnership."
    : own.checked ? "This video will be labeled Promotional content."
    : "Select your brand, a third party, or both to continue.";
  post.disabled = !privacy.value || !consent.checked || (disclose && !own.checked && !partner.checked);
}
form.addEventListener("input", event => {
  if (event.target !== consent) consent.checked = false;
  update();
});
form.addEventListener("submit", () => {
  post.disabled = true;
  post.textContent = "Sending…";
});
update();
