// Keep the navigation visible on desktop and compact on mobile.
(function () {
  var navigation = document.querySelector('.dash-navigation');
  if (!navigation) return;
  if (!window.matchMedia) return;
  var mobile = window.matchMedia('(max-width: 900px)');
  function updateNavigation() { navigation.open = !mobile.matches; }
  updateNavigation();
  if (mobile.addEventListener) mobile.addEventListener('change', updateNavigation);
  else if (mobile.addListener) mobile.addListener(updateNavigation);
})();
