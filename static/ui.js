/* Общие продуманные мелочи интерфейса: доступность, тема, состояния. */
(function () {
    'use strict';

    function markActiveLinks() {
        var selectors = [
            '.nav a.active',
            '.side-btn.active',
            '.admin-subnav a.active',
            '.rating-subtabs a.active',
            '.state-tabs a.active',
            '.res-tabs a.active'
        ];
        document.querySelectorAll(selectors.join(',')).forEach(function (link) {
            link.setAttribute('aria-current', 'page');
        });
    }

    function markLiveRegions() {
        document.querySelectorAll('.flash-message, .flash-top, .toast').forEach(function (node) {
            node.setAttribute('role', 'status');
            node.setAttribute('aria-live', 'polite');
            node.setAttribute('aria-atomic', 'true');
        });
    }

    function secureExternalLinks() {
        document.querySelectorAll('a[target="_blank"]').forEach(function (link) {
            link.setAttribute('rel', 'noopener noreferrer');
        });
    }

    function labelFields() {
        document.querySelectorAll('input:not([type="hidden"]), select, textarea').forEach(function (field) {
            if (field.getAttribute('aria-label') || field.getAttribute('aria-labelledby')) return;
            if (field.closest('label')) return;
            if (field.id) {
                var escaped = field.id.replace(/"/g, '\\"');
                if (document.querySelector('label[for="' + escaped + '"]')) return;
            }
            var label = field.getAttribute('placeholder') || field.getAttribute('name') || field.id || '';
            label = label.trim();
            if (label) field.setAttribute('aria-label', label);
        });
    }

    function syncThemeControls() {
        var isLight = document.body.classList.contains('light-theme');
        document.querySelectorAll('#theme-toggle, .theme-toggle').forEach(function (button) {
            button.setAttribute('aria-pressed', isLight ? 'true' : 'false');
            button.setAttribute('aria-label', isLight ? 'Включить тёмную тему' : 'Включить светлую тему');
            button.textContent = isLight ? '☀️' : '🌙';
        });
        var meta = document.querySelector('meta[name="theme-color"]');
        if (meta) meta.setAttribute('content', isLight ? '#fffbf2' : '#050101');
    }

    function init() {
        document.documentElement.classList.add('has-js');
        markActiveLinks();
        markLiveRegions();
        secureExternalLinks();
        labelFields();
        syncThemeControls();
    }

    if (document.readyState === 'loading') {
        document.addEventListener('DOMContentLoaded', init, {once: true});
    } else {
        init();
    }

    document.addEventListener('click', function (event) {
        if (event.target.closest('#theme-toggle, .theme-toggle')) {
            setTimeout(syncThemeControls, 0);
        }
    });
})();
