    (function () {
      var root = document.getElementById('browse');
      if (!root) return;
      var grid = document.getElementById('grid');
      var items = Array.prototype.slice.call(grid.children);
      var q = document.getElementById('q');
      var pick = document.getElementById('bPick');
      var size = document.getElementById('bSize');
      var side = document.getElementById('bSide');
      var count = document.getElementById('count');
      var none = document.getElementById('noResults');
      var pills = document.getElementById('bPills');
      var views = Array.prototype.slice.call(root.querySelectorAll('[data-view]'));
      var labels = {};
      views.forEach(function (b) { labels[b.getAttribute('data-view')] = b.firstChild.textContent; });
      var START = root.getAttribute('data-start');
      // Read by piece pages: the Gallery link returns to this view and the
      // pager walks its order.
      var SS_HASH = 'bdt-gallery-hash', SS_ORDER = 'bdt-gallery-order', LS_SIZE = 'bdt-preview-size';
      var state = { view: START, q: '', tag: '' };
      var selected = null;
      var wide = window.matchMedia('(min-width: 1121px)');

      var data = items.map(function (li) {
        var a = li.querySelector('a'), img = li.querySelector('img');
        var cat = li.getAttribute('data-cat');
        return {
          li: li, a: a, img: img, cat: cat, kind: li.getAttribute('data-kind'),
          best: li.hasAttribute('data-best'),
          tags: li.getAttribute('data-tags').split(' '),
          text: [a.textContent, img.alt, labels[cat], li.getAttribute('data-kind'),
            li.getAttribute('data-tags'), li.getAttribute('data-words')].join(' ').toLowerCase()
        };
      });

      function inView(d) {
        return state.view === 'all' || (state.view === 'best' ? d.best : d.cat === state.view || d.kind === state.view);
      }

      function el(tag, cls, text) {
        var n = document.createElement(tag);
        if (cls) n.className = cls;
        if (text) n.textContent = text;
        return n;
      }

      // The right-hand panel for the selected piece.
      function select(d) {
        if (selected === d) return;
        if (selected) selected.a.removeAttribute('aria-current');
        selected = d;
        side.textContent = '';
        if (!d) return;
        // No panel on narrow screens, so nothing to mark as selected.
        if (!wide.matches) return;
        d.a.setAttribute('aria-current', 'true');
        var img = el('img');
        img.width = 640; img.height = 360; img.alt = ''; img.src = d.img.getAttribute('src');
        side.appendChild(img);
        side.appendChild(el('h2', '', d.a.querySelector('.b-title').textContent));
        side.appendChild(el('p', '', d.a.querySelector('.b-sum').textContent));
        var row = el('div', 'stage-actions');
        var open = el('a', 'btn', 'Open this piece');
        open.href = d.a.getAttribute('href');
        row.appendChild(open);
        var script = d.li.getAttribute('data-script');
        if (script) {
          var src = el('a', 'btn quiet', 'View script');
          src.href = root.getAttribute('data-repo') + '/blob/main/' + script;
          row.appendChild(src);
        }
        side.appendChild(row);
        if (script) {
          var box = el('div', 'runbox');
          var cmd = 'blender --background --python ' + script + ' --';
          var pre = el('pre', '');
          cmd.split(' ').forEach(function (w, i) {
            if (i) pre.appendChild(document.createTextNode(' '));
            pre.appendChild(w[0] === '-' ? el('span', '', w) : document.createTextNode(w));
          });
          box.appendChild(pre);
          var copy = el('button', 'btn quiet small', 'Copy command');
          copy.type = 'button'; copy.setAttribute('data-copy', cmd);
          box.appendChild(copy);
          side.appendChild(box);
        }
        side.appendChild(el('p', 'b-cat', (d.kind === 'showcase' ? 'Finished prop, ' : 'Example, ') + labels[d.cat].toLowerCase()));
        side.scrollTop = 0;
      }

      function shown() { return data.filter(function (d) { return !d.li.hidden; }); }

      function apply() {
        var words = state.q.trim().toLowerCase().split(/\s+/).filter(Boolean);
        var topics = state.tag ? state.tag.split(',') : [];
        var n = 0;
        data.forEach(function (d) {
          // A search always looks through everything, whatever category is open.
          var on = (words.length || inView(d)) && topics.every(function (t) { return d.tags.indexOf(t) !== -1; }) &&
            words.every(function (w) { return d.text.indexOf(w) !== -1; });
          d.li.hidden = !on;
          if (on) n++;
        });
        grid.classList.remove('b-init');
        count.textContent = n + (n === 1 ? ' render' : ' renders');
        none.hidden = n > 0;
        views.forEach(function (b) {
          b.setAttribute('aria-pressed', !words.length && b.getAttribute('data-view') === state.view ? 'true' : 'false');
        });
        pick.value = words.length ? 'all' : state.view;
        pills.textContent = '';
        pills.hidden = !state.tag;
        if (state.tag) {
          var b = el('button', '', 'Topic: ' + topics.join(', ') + ' \u00d7');
          b.type = 'button';
          b.setAttribute('aria-label', 'Remove topic filter: ' + state.tag);
          b.addEventListener('click', function () { state.tag = ''; apply(); write(true); });
          pills.appendChild(b);
        }
        if (!selected || selected.li.hidden) select(shown()[0] || null);
      }

      // Same hash keys as before (q, tag, k, c), so shared links keep working.
      function write(push) {
        var p = [];
        if (state.q.trim()) p.push('q=' + encodeURIComponent(state.q.trim()));
        if (state.tag) p.push('tag=' + encodeURIComponent(state.tag));
        if (state.view === 'examples' || state.view === 'showcase') p.push('k=' + state.view);
        else if (state.view !== START) p.push('c=' + state.view);
        var url = location.pathname + location.search + (p.length ? '#' + p.join('&') : '');
        if (url !== location.pathname + location.search + location.hash) {
          history[push ? 'pushState' : 'replaceState'](null, '', url);
        }
        remember();
      }
      function remember() {
        try {
          // The gallery page opens on Everything, so name the landing's Best view.
          sessionStorage.setItem(SS_HASH, location.hash.indexOf('=') > 0 ? location.hash :
            state.view === 'best' ? '#c=best' : '');
          if (state.q.trim() || state.tag || state.view !== 'all') {
            sessionStorage.setItem(SS_ORDER, JSON.stringify(shown().map(function (d) { return [d.li.getAttribute('data-name'), d.a.querySelector('.b-title').textContent]; })));
          } else sessionStorage.removeItem(SS_ORDER);
        } catch (e) {}
      }

      function restore() {
        var h = {};
        location.hash.slice(1).split('&').forEach(function (kv) {
          var i = kv.indexOf('=');
          if (i < 0) return;
          var v = kv.slice(i + 1);
          try { v = decodeURIComponent(v); } catch (e) {}
          h[kv.slice(0, i)] = v;
        });
        var tags = (h.tag || '').split(',');
        var tag = tags[0];
        var view = h.c || h.k || (tag === 'showcase' ? tag : '');
        state.tag = tags.filter(function (t) {
          return data.some(function (d) { return d.tags.indexOf(t) !== -1; });
        }).join(',');
        // A topic link means every piece on that topic, not the opening set.
        state.view = Object.prototype.hasOwnProperty.call(labels, view) ? view : (state.tag ? 'all' : START);
        state.q = q.value = h.q || '';
        apply(); remember();
      }

      var timer = 0;  // pending URL update from typing
      function open(view) {
        clearTimeout(timer);
        state.view = view; state.q = q.value = ''; state.tag = '';
        select(null); apply(); write(true);
        // Keep the reader at the top of the new set, not deep in the old one.
        if (root.getBoundingClientRect().top < 0) {
          window.scrollTo(0, window.scrollY + root.querySelector('.b-app').getBoundingClientRect().top - 103);
        }
      }
      views.forEach(function (b) { b.addEventListener('click', function () { open(b.getAttribute('data-view')); }); });
      pick.addEventListener('change', function () { open(pick.value); });

      q.addEventListener('input', function () {
        state.q = q.value; select(null); apply();
        clearTimeout(timer); timer = setTimeout(write, 250);
      });
      document.getElementById('resetFilters').addEventListener('click', function () { open('all'); q.focus(); });

      // Wide screens: the first click selects, a second one opens. Keyboard
      // focus selects as it moves and Enter opens. Narrow screens just open.
      var wasSelected = false;
      function owner(t) {
        var li = t.closest && t.closest('.b-item');
        return li ? data[items.indexOf(li)] : null;
      }
      grid.addEventListener('pointerdown', function (e) { var d = owner(e.target); wasSelected = !!d && d === selected; });
      grid.addEventListener('focusin', function (e) { var d = owner(e.target); if (d) select(d); });
      grid.addEventListener('click', function (e) {
        var d = owner(e.target);
        if (!d || !wide.matches || e.detail === 0 || e.ctrlKey || e.metaKey || e.shiftKey || e.altKey) return;
        if (!wasSelected && e.detail === 1) { e.preventDefault(); select(d); }
      });
      grid.addEventListener('keydown', function (e) {
        var step = { ArrowRight: 1, ArrowLeft: -1, ArrowDown: 0, ArrowUp: 0 }[e.key];
        var d = owner(e.target);
        if (step === undefined || !d || e.ctrlKey || e.metaKey || e.altKey) return;
        var list = shown(), top = list[0].li.offsetTop, cols = 0;
        while (cols < list.length && list[cols].li.offsetTop === top) cols++;
        var to = list[list.indexOf(d) + (step || (e.key === 'ArrowDown' ? cols : -cols))];
        e.preventDefault();
        if (to) to.a.focus();
      });
      document.addEventListener('keydown', function (e) {
        if (e.ctrlKey || e.altKey || e.metaKey) return;
        var ae = document.activeElement;
        if (e.key === '/' && !(ae && /^(INPUT|TEXTAREA|SELECT)$/.test(ae.tagName))) {
          e.preventDefault(); q.focus(); q.select();
        } else if (e.key === 'Escape' && ae === q && q.value) {
          q.value = state.q = ''; select(null); apply(); write();
        }
      });
      wide.addEventListener('change', function () { var d = selected; select(null); select(d); });

      function setSize(v) { grid.style.setProperty('--b-size', v + 'px'); }
      try { var s = parseInt(localStorage.getItem(LS_SIZE), 10); if (s >= 150 && s <= 420) { size.value = s; setSize(s); } } catch (e) {}
      size.addEventListener('input', function () {
        setSize(size.value);
        try { localStorage.setItem(LS_SIZE, size.value); } catch (e) {}
      });

      // #install and other plain anchors are not browser state.
      function moved() { if (!location.hash || location.hash.indexOf('=') > 0) restore(); }
      window.addEventListener('hashchange', moved);
      window.addEventListener('popstate', moved);
      restore();
      // A shared filter link on the landing page starts at the browser.
      if (START === 'best' && location.hash.indexOf('=') > 0) root.scrollIntoView();
    })();
