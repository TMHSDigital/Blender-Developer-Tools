
    (function () {
      var hero = document.getElementById('heroZoom');
      var box = document.getElementById('lightbox');
      if (hero && box) {
        // <dialog>.showModal() traps focus, closes on Escape, and returns
        // focus to the hero button on close. The dialog fills the viewport,
        // so a click whose target is the dialog itself is a backdrop click.
        var full = box.querySelector('img');
        var nativeBtn = document.getElementById('lightboxNative');
        function setNative(on) {
          box.classList.toggle('native', on);
          nativeBtn.setAttribute('aria-pressed', on ? 'true' : 'false');
          nativeBtn.textContent = on ? 'Fit to screen' : 'Actual size';
        }
        function zoom() { setNative(false); box.showModal(); }
        hero.addEventListener('click', zoom);
        document.getElementById('stageImg').addEventListener('click', zoom);
        box.addEventListener('click', function (e) { if (e.target === box) box.close(); });
        document.getElementById('lightboxClose').addEventListener('click', function () { box.close(); });
        full.addEventListener('click', function () { setNative(!box.classList.contains('native')); });
        nativeBtn.addEventListener('click', function () { setNative(!box.classList.contains('native')); });
      }

      // Back to the gallery with the filters the reader left it with, and
      // page through that filtered order when there is one (both written by
      // the gallery index into sessionStorage; absent, the static links stay).
      var here = location.pathname.replace(/[/]$/, '').split('/').pop();
      try {
        var savedHash = sessionStorage.getItem('bdt-gallery-hash');
        var crumb = document.getElementById('crumbGallery');
        if (crumb && savedHash) crumb.setAttribute('href', '../' + savedHash);
        // Pairs of [name, title], in the order the reader last saw.
        var order = JSON.parse(sessionStorage.getItem('bdt-gallery-order') || '[]');
        var at = order.findIndex(function (o) { return o[0] === here; });
        if (at !== -1) {
          document.querySelectorAll('.pager').forEach(function (nav) {
            nav.textContent = '';
            [[order[at - 1], 'prev', 'Previous: '], [order[at + 1], 'next', 'Next: ']].forEach(function (s) {
              if (!s[0]) return;
              var a = document.createElement('a');
              a.rel = s[1]; a.href = '../' + s[0][0] + '/'; a.textContent = s[2] + s[0][1];
              nav.appendChild(a);
            });
            var pos = document.createElement('span');
            pos.className = 'pager-pos';
            pos.textContent = (at + 1) + ' of ' + order.length + ' in your selection';
            nav.appendChild(pos);
          });
        }
      } catch (e) {}

      document.querySelectorAll('.md pre').forEach(function (block) {
        var wrap = document.createElement('div'), btn = document.createElement('button');
        wrap.className = 'codewrap';
        block.parentNode.insertBefore(wrap, block);
        wrap.appendChild(block);
        btn.type = 'button'; btn.className = 'btn quiet small'; btn.textContent = 'Copy';
        btn.setAttribute('data-copy', block.textContent);
        wrap.appendChild(btn);
      });

      // Left/right arrows page between entries, but only when nothing has
      // focus and nothing is selected: a focused control, a scrolled code
      // block, or a text selection keeps its own arrow keys. A click inside a
      // code block does not always move focus (or a selection), so also keep
      // the arrows when the last click landed in one that scrolls sideways
      // (#398).
      var lastPointer = null;
      document.addEventListener('pointerdown', function (e) { lastPointer = e.target; }, true);
      document.addEventListener('keydown', function (e) {
        if (e.ctrlKey || e.altKey || e.metaKey || e.shiftKey) return;
        if (box && box.open) return;
        var scroller = lastPointer && lastPointer.closest
          && lastPointer.closest('pre, .table-wrap');
        if (scroller && scroller.scrollWidth > scroller.clientWidth) return;
        var ae = document.activeElement;
        if (ae && ae !== document.body && ae !== document.documentElement) return;
        var sel = window.getSelection && window.getSelection();
        if (sel && !sel.isCollapsed) return;
        var rel = e.key === 'ArrowLeft' ? 'prev' : e.key === 'ArrowRight' ? 'next' : '';
        if (!rel) return;
        var a = document.querySelector('.pager a[rel="' + rel + '"]');
        if (a) { location.href = a.href; }
      });
    })();
