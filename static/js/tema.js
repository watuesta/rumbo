// El botón de tema pasa por automático (sigue al sistema), claro y oscuro, y
// recuerda la elección en este dispositivo. En automático no se guarda nada.
// El tema guardado se aplica antes de pintar con el script en línea de base.html.
(function () {
  var raiz = document.documentElement;
  var boton = document.querySelector("[data-cambiar-tema]");
  var siguiente = { auto: "light", light: "dark", dark: "auto" };
  var nombres = { auto: "automático", light: "claro", dark: "oscuro" };

  function modoActual() {
    var tema = raiz.dataset.theme;
    return tema === "light" || tema === "dark" ? tema : "auto";
  }

  function actualizar() {
    var modo = modoActual();
    var meta = document.querySelector('meta[name="theme-color"]');
    if (meta) meta.content = getComputedStyle(raiz).getPropertyValue("--fondo").trim();
    if (boton) {
      var texto = "Tema: " + nombres[modo] + ". Cambiar a " + nombres[siguiente[modo]];
      boton.dataset.modo = modo;
      boton.setAttribute("aria-label", texto);
      boton.title = texto;
    }
    document.dispatchEvent(new CustomEvent("rumbo:tema"));
  }

  if (boton) {
    boton.addEventListener("click", function () {
      var nuevo = siguiente[modoActual()];
      try {
        if (nuevo === "auto") localStorage.removeItem("rumbo-tema");
        else localStorage.setItem("rumbo-tema", nuevo);
      } catch (e) {}
      if (nuevo === "auto") delete raiz.dataset.theme;
      else raiz.dataset.theme = nuevo;
      actualizar();
    });
  }

  // En automático, la app cambia sola si el sistema pasa de claro a oscuro.
  matchMedia("(prefers-color-scheme: light)").addEventListener("change", actualizar);
  actualizar();
})();
