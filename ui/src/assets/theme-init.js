/* Thème avant le premier rendu (aucun flash), exécuté en tête de <body>.
   - Page de l'appliance (fenêtre de premier niveau) : préférence Automatique / Clair / Sombre gardée dans le
     navigateur (localStorage kvcp.theme) ; « auto » (défaut) = thème du système, suivi en direct par SdkService.
   - Vues du plugin dans le vSphere Client (cadre) : le thème est celui du vSphere Client, connu seulement quand le
     SDK est prêt ; la page reste invisible jusque-là (SdkService.appliquerTheme), 3 s au plus. */
(function () {
  var b = document.body, t = 'light';
  var cadre = false;
  try { cadre = window.self !== window.top; } catch (e) { cadre = true; }
  var sombre = !!(window.matchMedia && window.matchMedia('(prefers-color-scheme: dark)').matches);
  if (cadre) {
    t = sombre ? 'dark' : 'light';
    b.style.visibility = 'hidden';
    setTimeout(function () { b.style.visibility = ''; }, 3000);
  } else {
    var p = 'auto';
    try { p = localStorage.getItem('kvcp.theme') || 'auto'; } catch (e) { /* stockage indisponible */ }
    t = p === 'light' || p === 'dark' ? p : (sombre ? 'dark' : 'light');
  }
  b.setAttribute('cds-theme', t);
  document.documentElement.style.colorScheme = t;
})();
