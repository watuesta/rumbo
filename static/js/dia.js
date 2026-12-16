// En escritorio el desplegable de medidas y peso sale abierto. En el celular se
// queda como lo manda el servidor: abierto solo si ese día ya tiene datos.
(function () {
  var medidas = document.querySelector("details.medidas");
  if (medidas && window.matchMedia("(min-width: 1024px)").matches) {
    medidas.open = true;
  }
})();
