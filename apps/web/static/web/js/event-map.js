/*
 * Events page map: one circle per venue, with a popup linking to the events held there.
 * Progressive enhancement: without JS (or Leaflet) the list and calendar still work.
 */
(function () {
  'use strict';

  var box = document.getElementById('events-map');
  var data = document.getElementById('map-points');
  if (!box || !data || !window.L) return;

  function text(tag, className, value) {
    var el = document.createElement(tag);
    el.className = className;
    el.textContent = value; // textContent only: titles and venues are user content
    return el;
  }

  // Events at the same spot share one marker, so none of them is hidden under another.
  var venues = new Map();
  JSON.parse(data.textContent).forEach(function (point) {
    var key = point.lat + ',' + point.lng;
    if (!venues.has(key)) venues.set(key, []);
    venues.get(key).push(point);
  });

  var map = L.map(box, { scrollWheelZoom: false });
  L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png', {
    maxZoom: 19,
    // Django sends "Referrer-Policy: same-origin", but OpenStreetMap refuses tiles without a referrer.
    referrerPolicy: 'strict-origin-when-cross-origin',
    attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors',
  }).addTo(map);

  var bounds = [];
  venues.forEach(function (events) {
    var position = [events[0].lat, events[0].lng];
    var popup = document.createElement('div');
    popup.className = 'max-h-40 space-y-2 overflow-y-auto';
    events.forEach(function (event) {
      var link = document.createElement('a');
      link.href = event.url;
      link.appendChild(text('span', 'block font-semibold', event.title));
      link.appendChild(text('span', 'block text-xs text-slate-500', event.meta));
      popup.appendChild(link);
    });
    L.circleMarker(position, { radius: 8, color: '#ffffff', weight: 2, fillColor: '#4f46e5', fillOpacity: 1 })
      .bindPopup(popup)
      .addTo(map);
    bounds.push(position);
  });
  map.fitBounds(bounds, { padding: [24, 24], maxZoom: 14 });
})();
