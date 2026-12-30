(function () {
    'use strict';
    const path = window.location.pathname;
    if (path.indexOf('/admin') === 0) return;

    const nav = document.querySelector('.nav');
    if (nav && !nav.querySelector('a[href="/reservoir"]')) {
        const link = document.createElement('a');
        link.href = '/reservoir';
        if (path.indexOf('/reservoir') === 0) link.className = 'active';
        link.innerHTML = '<span class="nav-full">Резервуар</span><span class="nav-short">Резервуар</span>';
        const calculatorLink = nav.querySelector('a[href="/calculator"]');
        const adminLink = nav.querySelector('.nav-admin');
        nav.insertBefore(link, calculatorLink || adminLink || null);
    }

    const sideNav = document.querySelector('.side-nav');
    if (sideNav && !sideNav.querySelector('a[href="/reservoir"]')) {
        const sideLink = document.createElement('a');
        sideLink.href = '/reservoir';
        sideLink.className = 'side-btn' + (path.indexOf('/reservoir') === 0 ? ' active' : '');
        sideLink.innerHTML = 'Резервуар <span class="arrow">→</span>';
        const calculator = sideNav.querySelector('a[href="/calculator"]');
        sideNav.insertBefore(sideLink, calculator || null);
    }

    // Тонкая полоса прогресса появляется только если переход длится
    // дольше 120 мс. Так мгновенные переходы не мигают, а медленные
    // получают понятный отклик.
    const progress = document.createElement('div');
    progress.className = 'nav-progress';
    progress.setAttribute('aria-hidden', 'true');
    document.body.appendChild(progress);

    let progressTimer = 0;

    function isNormalLeftClick(event) {
        return event.button === 0 && !event.metaKey && !event.ctrlKey
            && !event.shiftKey && !event.altKey;
    }

    function isInternalNavigation(url) {
        if (url.origin !== window.location.origin) return false;
        if (url.pathname === window.location.pathname && url.search === window.location.search) return false;
        if (url.pathname.indexOf('/logout') === 0) return false;
        if (url.pathname.indexOf('/language/') === 0) return false;
        return true;
    }

    function startProgress() {
        clearTimeout(progressTimer);
        document.documentElement.classList.add('is-navigating');
        // На случай, если переход отменён скачиванием или JS-обработчиком.
        progressTimer = setTimeout(() => {
            document.documentElement.classList.remove('is-navigating');
        }, 15000);
    }

    document.addEventListener('click', event => {
        if (event.defaultPrevented || !isNormalLeftClick(event)) return;
        const link = event.target.closest('a[href]');
        if (!link) return;
        if (link.target && link.target !== '_self') return;
        if (link.hasAttribute('download')) return;
        const href = link.getAttribute('href') || '';
        if (!href || href.charAt(0) === '#' || href.indexOf('javascript:') === 0) return;
        try {
            if (!isInternalNavigation(new URL(link.href, window.location.href))) return;
        } catch (error) {
            return;
        }
        startProgress();
    });

    document.addEventListener('submit', event => {
        if (event.defaultPrevented) return;
        if (event.target && event.target.target && event.target.target !== '_self') return;
        startProgress();
    });

    window.addEventListener('pageshow', () => {
        clearTimeout(progressTimer);
        document.documentElement.classList.remove('is-navigating');
    });
})();
