(() => {
    const body = document.body;
    const sidebar = document.getElementById('internalSidebar');
    const main = document.getElementById('internalMainShell');
    if (!sidebar || !main) return;

    const desktopQuery = window.matchMedia('(min-width: 901px)');
    const toggles = [...document.querySelectorAll('[data-sidebar-toggle]')];
    const closers = [...document.querySelectorAll('[data-sidebar-close]')];
    const desktopToggle = sidebar.querySelector('[data-sidebar-toggle]');
    const mobileToggle = main.querySelector('[data-sidebar-toggle]');
    const mobileClose = sidebar.querySelector('[data-sidebar-close]');
    const nav = sidebar.querySelector('[data-sidebar-nav]');
    const account = document.querySelector('[data-internal-account]');
    const skipLink = document.querySelector('.li-skip-link');
    const storageKey = 'lumispixel.internal.sidebar.collapsed';
    let collapsed = false;
    let opener = null;
    try { collapsed = window.localStorage.getItem(storageKey) === 'true'; } catch (_) {}

    const setExpandedState = (expanded) => {
        toggles.forEach(button => button.setAttribute('aria-expanded', String(expanded)));
        if (mobileToggle) mobileToggle.setAttribute('aria-label', expanded ? 'Close navigation' : 'Open navigation');
        if (desktopToggle) {
            const label = expanded ? 'Collapse sidebar' : 'Expand sidebar';
            desktopToggle.setAttribute('aria-label', label);
            desktopToggle.title = label;
        }
    };

    // Reveal the active module in the nav's own scroll area, without moving focus.
    const revealActiveModule = () => {
        const active = nav?.querySelector('[aria-current="location"]');
        if (!active || !nav.clientHeight) return;
        const container = nav.getBoundingClientRect();
        const item = active.getBoundingClientRect();
        if (item.top < container.top) nav.scrollTop -= container.top - item.top;
        else if (item.bottom > container.bottom) nav.scrollTop += item.bottom - container.bottom;
    };

    const setDesktop = () => {
        body.classList.remove('is-mobile-nav-open');
        body.classList.toggle('is-sidebar-collapsed', collapsed);
        sidebar.removeAttribute('aria-hidden');
        sidebar.removeAttribute('aria-modal');
        sidebar.removeAttribute('role');
        sidebar.inert = false;
        main.inert = false;
        if (skipLink) skipLink.inert = false;
        setExpandedState(!collapsed);
        revealActiveModule();
        opener = null;
    };

    const closeMobile = (restoreFocus = true) => {
        if (desktopQuery.matches) return;
        body.classList.remove('is-mobile-nav-open', 'is-sidebar-collapsed');
        main.inert = false;
        if (skipLink) skipLink.inert = false;
        if (restoreFocus || sidebar.contains(document.activeElement)) {
            (opener || mobileToggle)?.focus();
        }
        sidebar.setAttribute('aria-hidden', 'true');
        sidebar.removeAttribute('aria-modal');
        sidebar.removeAttribute('role');
        sidebar.inert = true;
        setExpandedState(false);
        opener = null;
    };

    const openMobile = (button) => {
        opener = button;
        if (account) account.open = false;
        body.classList.add('is-mobile-nav-open');
        sidebar.removeAttribute('aria-hidden');
        sidebar.setAttribute('role', 'dialog');
        sidebar.setAttribute('aria-modal', 'true');
        sidebar.inert = false;
        setExpandedState(true);
        mobileClose?.focus();
        revealActiveModule();
        main.inert = true;
        if (skipLink) skipLink.inert = true;
    };

    toggles.forEach(button => button.addEventListener('click', () => {
        if (desktopQuery.matches) {
            collapsed = !collapsed;
            try { window.localStorage.setItem(storageKey, String(collapsed)); } catch (_) {}
            setDesktop();
        } else if (body.classList.contains('is-mobile-nav-open')) {
            closeMobile();
        } else {
            openMobile(button);
        }
    }));
    closers.forEach(button => button.addEventListener('click', () => closeMobile()));
    nav?.addEventListener('click', event => {
        if (!desktopQuery.matches && event.target.closest('a')) closeMobile(false);
    });

    document.addEventListener('keydown', event => {
        if (!body.classList.contains('is-mobile-nav-open')) return;
        if (event.key === 'Escape') {
            event.preventDefault();
            closeMobile();
        }
        if (event.key === 'Tab') {
            const focusable = [...sidebar.querySelectorAll('a[href], button:not([disabled])')]
                .filter(element => element.getClientRects().length && element.tabIndex >= 0);
            const first = focusable[0], last = focusable[focusable.length - 1];
            if (!first) return;
            if (event.shiftKey && (document.activeElement === first || !sidebar.contains(document.activeElement))) {
                event.preventDefault();
                last.focus();
            } else if (!event.shiftKey && (document.activeElement === last || !sidebar.contains(document.activeElement))) {
                event.preventDefault();
                first.focus();
            }
        }
    });

    const handleBreakpointChange = () => {
        if (desktopQuery.matches) {
            const focusedMobile = document.activeElement === mobileClose || document.activeElement === mobileToggle;
            setDesktop();
            if (focusedMobile) desktopToggle?.focus();
        } else {
            closeMobile(false);
        }
    };
    if (desktopQuery.addEventListener) desktopQuery.addEventListener('change', handleBreakpointChange);
    else desktopQuery.addListener(handleBreakpointChange);

    if (account) {
        account.addEventListener('toggle', () => {
            if (!account.open) {
                account.querySelectorAll('[data-workspace-switcher][open]').forEach(item => { item.open = false; });
            }
        });
        document.addEventListener('click', event => {
            if (account.open && !account.contains(event.target)) account.open = false;
        });
        account.addEventListener('keydown', event => {
            if (event.key === 'Escape' && account.open) {
                const switcher = event.target.closest('[data-workspace-switcher][open]');
                if (switcher) {
                    switcher.open = false;
                    switcher.querySelector('summary').focus();
                } else {
                    account.open = false;
                    account.querySelector('summary').focus();
                }
                event.preventDefault();
                event.stopPropagation();
            }
        });
    }
    body.classList.add('is-internal-nav-ready');
    handleBreakpointChange();
})();
