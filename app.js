const authForm = document.querySelector("#auth-form");
const formTitle = document.querySelector("#form-title-text");
const submitButton = authForm.querySelector(".submit-button");
const passwordInput = document.querySelector("#password");
const switchCopy = document.querySelector("#switch-copy");
const switchButton = document.querySelector("#switch-mode");
const formMessage = document.querySelector("#form-message");

let isSignUp = false;

switchButton.addEventListener("click", () => {
  isSignUp = !isSignUp;
  formMessage.textContent = "";
  formTitle.textContent = isSignUp ? "Sign up" : "Login";
  submitButton.textContent = isSignUp ? "Create account" : "Login";
  switchCopy.textContent = isSignUp ? "Already have an account?" : "New to OpenMic?";
  switchButton.textContent = isSignUp ? "Login" : "Sign up";
  passwordInput.autocomplete = isSignUp ? "new-password" : "current-password";

  let nameInput = document.querySelector("#name");
  if (isSignUp && !nameInput) {
    nameInput = document.createElement("input");
    nameInput.id = "name";
    nameInput.name = "name";
    nameInput.type = "text";
    nameInput.autocomplete = "name";
    nameInput.placeholder = "Your name";
    nameInput.required = true;
    const nameLabel = document.createElement("label");
    nameLabel.className = "sr-only";
    nameLabel.htmlFor = nameInput.id;
    nameLabel.textContent = "Your name";
    authForm.insertBefore(nameInput, authForm.firstElementChild);
    authForm.insertBefore(nameLabel, nameInput);
  } else if (!isSignUp && nameInput) {
    nameInput.previousElementSibling.remove();
    nameInput.remove();
  }
});

authForm.addEventListener("submit", (event) => {
  event.preventDefault();
  formMessage.textContent = "The sign-in screen is ready. Account access needs to be connected.";
});
