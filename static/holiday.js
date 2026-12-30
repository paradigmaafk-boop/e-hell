(function () {
    'use strict';

    // Новогоднее оформление работает только в декабре и январе.
    const month = new Date().getMonth();
    if (month !== 11 && month !== 0) return;
    if (window.matchMedia('(prefers-reduced-motion: reduce)').matches) return;

    const canvas = document.createElement('canvas');
    canvas.id = 'ny-snow';
    canvas.setAttribute('aria-hidden', 'true');
    document.body.appendChild(canvas);
    const ctx = canvas.getContext('2d');
    if (!ctx) return;

    let width = 0;
    let height = 0;
    let flakes = [];
    let lastFrame = 0;

    function createFlakes() {
        // Снежинок немного: эффект не должен конкурировать за CPU с интерфейсом.
        const count = Math.max(12, Math.min(28, Math.floor(width / 48)));
        flakes = Array.from({length: count}, () => ({
            x: Math.random() * width,
            y: Math.random() * height,
            r: 0.8 + Math.random() * 1.6,
            speed: 0.2 + Math.random() * 0.55,
            drift: (Math.random() - 0.5) * 0.22,
            sway: 0.2 + Math.random() * 0.7,
            phase: Math.random() * Math.PI * 2,
            alpha: 0.22 + Math.random() * 0.4,
            warm: Math.random() > 0.72
        }));
    }

    function resize() {
        width = window.innerWidth;
        height = window.innerHeight;
        // DPR 1 достаточно для мелких точек и заметно дешевле для отрисовки.
        canvas.width = width;
        canvas.height = height;
        createFlakes();
    }

    function draw(time) {
        window.requestAnimationFrame(draw);
        if (document.hidden) return;
        // ~30 кадров в секунду вместо 60: глазу достаточно, нагрузка вдвое ниже.
        if (time - lastFrame < 33) return;
        lastFrame = time;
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
    }

    window.addEventListener('resize', resize, {passive: true});
    resize();
    window.requestAnimationFrame(draw);
})();
