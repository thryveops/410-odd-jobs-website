/* Shared behaviour for the generated SEO pages (see scripts/build-pages.py).
   The attribution and conversion blocks are copied from /junk-removal/ so
   leads from these pages are attributed the same way. */
(function () {
  'use strict';

  // ─── Live vs preview ─────────────────────────────────────────────
  // These pages are reviewed on a staging copy before they go live. Off the
  // real domain, a form submit would still email Ahmad a real-looking lead
  // and land on the live /thank-you/ page, which fires a Google Ads
  // conversion. So anywhere but 410oddjobs.com, block the submit, skip the
  // call/text conversions, and say plainly that this is a preview.
  var LIVE = /(^|\.)410oddjobs\.com$/.test(window.location.hostname);
  window.__410_LIVE = LIVE;

  if (!LIVE) {
    var banner = document.createElement('div');
    banner.className = 'preview-banner';
    banner.setAttribute('role', 'note');
    banner.innerHTML = '<strong>Preview for review</strong> · This page is not live yet. ' +
      'The quote form is switched off here, so nothing gets sent.';
    document.body.insertBefore(banner, document.body.firstChild);
  }

  // ─── Ad attribution ──────────────────────────────────────────────
  // Copy the click identifiers Google appends to the URL into hidden form
  // fields, so each lead email records which campaign/keyword produced it.
  var params = new URLSearchParams(window.location.search);
  var map = {
    'gclid': 'f-gclid',
    'utm_source': 'f-utm-source',
    'utm_medium': 'f-utm-medium',
    'utm_campaign': 'f-utm-campaign',
    'utm_term': 'f-utm-term',
    'utm_content': 'f-utm-content'
  };
  Object.keys(map).forEach(function (key) {
    var value = params.get(key);
    var field = document.getElementById(map[key]);
    if (value && field) field.value = value;
  });
  try {
    var gclid = params.get('gclid');
    if (gclid) {
      localStorage.setItem('_410_gclid', JSON.stringify({ v: gclid, t: Date.now() }));
    } else {
      var saved = JSON.parse(localStorage.getItem('_410_gclid') || 'null');
      var gField = document.getElementById('f-gclid');
      if (saved && gField && Date.now() - saved.t < 3600000) gField.value = saved.v;
    }
  } catch (e) { /* storage blocked: attribution is best-effort */ }

  // ─── Call / text conversions ─────────────────────────────────────
  // Same empty labels as /junk-removal/ and /quote/: Patrick (MarketKeep) is
  // creating these conversion actions. When the send_to values arrive, paste
  // them here AND in those two pages.
  var CONVERSIONS = {
    call: '',
    text: ''
  };
  document.querySelectorAll('[data-conversion]').forEach(function (link) {
    link.addEventListener('click', function () {
      if (!LIVE || typeof window.gtag !== 'function') return;
      var sendTo = CONVERSIONS[link.getAttribute('data-conversion')];
      if (sendTo) window.gtag('event', 'conversion', { 'send_to': sendTo });
    });
  });

  // ─── Quote form ──────────────────────────────────────────────────
  var form = document.getElementById('quote-form');
  if (form) {
    form.addEventListener('submit', function (event) {
      var btn = form.querySelector('.btn-submit');
      if (!LIVE) {
        event.preventDefault();
        if (!form.querySelector('.form-preview-note')) {
          var note = document.createElement('p');
          note.className = 'form-preview-note';
          note.setAttribute('role', 'status');
          note.textContent = 'Preview only: on the live site, this sends the quote request ' +
            'to 410 Odd Jobs and opens the thank-you page. Nothing was sent.';
          btn.insertAdjacentElement('afterend', note);
        }
        return;
      }
      btn.textContent = 'Sending...';
      btn.disabled = true;
    });
  }

  // ─── Photo viewer (/our-work/) ───────────────────────────────────
  // Each thumbnail is a plain link to the full photo, so it still works
  // without JS; with it, the photo opens in a dialog instead.
  var box = document.querySelector('.lightbox');
  if (box && typeof box.showModal === 'function') {
    var boxImg = box.querySelector('img');
    var boxCap = box.querySelector('.lightbox-caption');
    document.querySelectorAll('.gal-link').forEach(function (link) {
      link.addEventListener('click', function (event) {
        event.preventDefault();
        var thumb = link.querySelector('img');
        boxImg.src = link.getAttribute('href');
        boxImg.alt = thumb ? thumb.alt : '';
        boxCap.textContent = link.getAttribute('data-caption') || '';
        box.showModal();
      });
    });
    // Clicking the dark backdrop (outside the photo) closes it.
    box.addEventListener('click', function (event) {
      if (event.target === box) box.close();
    });
  }

  // ─── Holiday animation ───────────────────────────────────────────
  // Pause the lights and snow while the hero is scrolled out of view, so
  // they don't burn battery under the rest of the page.
  var fx = document.querySelector('.holiday-fx');
  if (fx && 'IntersectionObserver' in window) {
    new IntersectionObserver(function (entries) {
      fx.classList.toggle('paused', !entries[0].isIntersecting);
    }).observe(fx);
  }

  var year = document.getElementById('year');
  if (year) year.textContent = new Date().getFullYear();
})();
