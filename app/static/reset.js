const token = new URLSearchParams(window.location.hash.slice(1)).get("token");

if (token) {
    document.querySelector("#token").value = token;
    window.history.replaceState(null, "", "/reset-password");
}
