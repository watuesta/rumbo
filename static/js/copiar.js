// Botones "Copiar" junto a un campo de solo lectura (token y dirección de Apple Salud).
(function () {
  document.querySelectorAll("[data-copiar]").forEach(function (boton) {
    boton.addEventListener("click", function () {
      var campo = document.getElementById(boton.dataset.copiar);
      var listo = function () {
        boton.textContent = "Copiado";
        setTimeout(function () { boton.textContent = "Copiar"; }, 2000);
      };
      if (navigator.clipboard && window.isSecureContext) {
        navigator.clipboard.writeText(campo.value).then(listo);
      } else {
        // Sin HTTPS (en local) no hay portapapeles: se selecciona para copiarlo a mano.
        campo.focus();
        campo.select();
      }
    });
  });
})();
