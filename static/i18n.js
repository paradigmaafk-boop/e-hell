(() => {
    const info = window.__I18N__ || {lang: 'ru', next: '/'};
    const lang = info.lang === 'en' ? 'en' : 'ru';

    function addLanguageSwitch() {
        const right = document.querySelector('.header-right');
        if (!right || right.querySelector('.lang-switch')) return;
        const next = encodeURIComponent(info.next || '/');
        const box = document.createElement('div');
        box.className = 'lang-switch';
        box.setAttribute('aria-label', 'Language');
        box.innerHTML =
            '<a href="/language/ru?next=' + next + '" class="' + (lang === 'ru' ? 'active' : '') + '" title="Русский">RUS</a>' +
            '<a href="/language/en?next=' + next + '" class="' + (lang === 'en' ? 'active' : '') + '" title="English">EN</a>';
        right.appendChild(box);

        if (info.admin && info.unread) {
            const bell = document.createElement('a');
            bell.className = 'header-bell';
            bell.href = '/admin/applications';
            bell.title = lang === 'en' ? 'Applications' : 'Заявки';
            bell.setAttribute('aria-label', bell.title);
            bell.innerHTML =
                '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" ' +
                'stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">' +
                '<path d="M18 8a6 6 0 0 0-12 0c0 7-3 7-3 9h18c0-2-3-2-3-9"></path>' +
                '<path d="M10.3 21a2 2 0 0 0 3.4 0"></path></svg>';
            if (info.unread) {
                const count = document.createElement('span');
                count.className = 'header-bell-count';
                count.textContent = info.unread;
                bell.appendChild(count);
            }
            right.appendChild(bell);
        }
    }

    addLanguageSwitch();
    document.body.classList.remove('light-theme');
})();
