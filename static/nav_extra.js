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
})();
