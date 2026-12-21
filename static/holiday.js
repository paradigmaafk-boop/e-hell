(function () {
    'use strict';

    // Новогоднее оформление работает только в декабре и январе.
    const now = new Date();
    const month = now.getMonth();
    if (month !== 11 && month !== 0) return;

    const lang = (window.__I18N__ && window.__I18N__.lang) || 'ru';
    const isDecember = month === 11;
    const greetingText = lang === 'en'
        ? 'Happy New Year!'
        : (isDecember ? 'С наступающим Новым годом!' : 'С Новым годом!');

    const style = document.createElement('style');
    style.id = 'new-year-style';
    style.textContent = `
        .ny-greeting {
            display: inline-flex;
            align-items: center;
            gap: 0.4rem;
            padding: 0.28rem 0.7rem 0.3rem;
            border: 1px solid rgba(255, 190, 90, 0.34);
            border-radius: 999px;
            background:
                linear-gradient(135deg, rgba(255, 69, 0, 0.16), rgba(255, 184, 0, 0.07));
            color: #ffe0a3;
            font-family: 'Cormorant Garamond', Georgia, serif;
            font-size: 0.92rem;
            font-weight: 600;
            letter-spacing: 0.02em;
            white-space: nowrap;
            box-shadow: inset 0 0 16px rgba(255, 160, 40, 0.07), 0 0 16px rgba(255, 100, 0, 0.08);
            animation: nyGlow 3.6s ease-in-out infinite alternate;
        }
        .ny-greeting::before {
            content: '❄';
            color: #fff4cf;
            font-size: 0.85rem;
            text-shadow: 0 0 8px rgba(255, 220, 140, 0.8);
            animation: nyTwinkle 2.8s ease-in-out infinite alternate;
        }
        @keyframes nyTwinkle {
            from { opacity: 0.55; transform: rotate(-8deg) scale(0.94); }
            to { opacity: 1; transform: rotate(8deg) scale(1.06); }
        }
        @keyframes nyGlow {
            from { box-shadow: inset 0 0 14px rgba(255, 160, 40, 0.05), 0 0 10px rgba(255, 100, 0, 0.04); }
            to { box-shadow: inset 0 0 20px rgba(255, 160, 40, 0.12), 0 0 20px rgba(255, 100, 0, 0.12); }
        }
        #ny-snow {
            position: fixed;
            inset: 0;
            width: 100vw;
            height: 100vh;
            z-index: 0;
            pointer-events: none;
            opacity: 0.7;
        }
        @media (max-width: 900px) {
            .ny-greeting { display: none; }
        }
        @media (prefers-reduced-motion: reduce) {
            .ny-greeting, .ny-greeting::before { animation: none; }
        }
    `;
    document.head.appendChild(style);

    const headerRight = document.querySelector('.header-right');
    if (headerRight && !headerRight.querySelector('.ny-greeting')) {
        const greeting = document.createElement('span');
        greeting.className = 'ny-greeting';
        greeting.textContent = greetingText;
        const themeToggle = headerRight.querySelector('#theme-toggle');
        headerRight.insertBefore(greeting, themeToggle || null);
    }

    if (window.matchMedia('(prefers-reduced-motion: reduce)').matches) return;

    const canvas = document.createElement('canvas');
    canvas.id = 'ny-snow';
    canvas.setAttribute('aria-hidden', 'true');
    document.body.appendChild(canvas);
    const ctx = canvas.getContext('2d');
    if (!ctx) return;

    let width = 0;
    let height = 0;
    let dpr = 1;
    let flakes = [];

    function createFlakes() {
        const count = Math.max(16, Math.min(45, Math.floor(width / 32)));
        flakes = Array.from({length: count}, () => ({
            x: Math.random() * width,
            y: Math.random() * height,
            r: 0.8 + Math.random() * 1.7,
            speed: 0.2 + Math.random() * 0.6,
            drift: (Math.random() - 0.5) * 0.25,
            sway: 0.2 + Math.random() * 0.8,
            phase: Math.random() * Math.PI * 2,
            alpha: 0.22 + Math.random() * 0.45,
            warm: Math.random() > 0.72
        }));
    }

    function resize() {
        width = window.innerWidth;
        height = window.innerHeight;
        dpr = Math.min(window.devicePixelRatio || 1, 1.5);
        canvas.width = Math.floor(width * dpr);
        canvas.height = Math.floor(height * dpr);
        ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
        createFlakes();
    }

    function draw(time) {
        ctx.clearRect(0, 0, width, height);
        for (const f of flakes) {
            f.y += f.speed;
            f.x += f.drift + Math.sin(time / 1700 + f.phase) * f.sway * 0.12;
            if (f.y > height + 8) {
                f.y = -8;
                f.x = Math.random() * width;
            }
            if (f.x < -8) f.x = width + 8;
            if (f.x > width + 8) f.x = -8;

            ctx.beginPath();
            ctx.fillStyle = f.warm
                ? 'rgba(255, 214, 145, ' + f.alpha + ')'
                : 'rgba(255, 250, 238, ' + f.alpha + ')';
            ctx.arc(f.x, f.y, f.r, 0, Math.PI * 2);
            ctx.fill();
        }
        window.requestAnimationFrame(draw);
    }

    window.addEventListener('resize', resize, {passive: true});
    resize();
    window.requestAnimationFrame(draw);
})();
