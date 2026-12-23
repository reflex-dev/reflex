"""Docpage utilities for the right-hand table of contents."""


def right_sidebar_item_highlight() -> str:
    """Bind table-of-contents highlighting to the mounted documentation page.

    Returns:
        A React ref callback that disconnects observers and events on unmount.
    """
    return r"""(main) => {
        const toc = main?.querySelector('#toc-navigation');
        if (!toc) return;

        const activeClasses = [
            'text-primary',
            'dark:text-primary-hover',
            'shadow-[1.5px_0_0_0_var(--foreground)_inset]',
            'dark:shadow-[1.5px_0_0_0_var(--primary)_inset]',
        ];
        const links = new Map();
        let current = toc.querySelector('a[aria-current="location"]');

        // URL.hash is percent-encoded, while the corresponding DOM ID is raw text.
        function fragment(hash) {
            try { return decodeURIComponent(hash.slice(1)); }
            catch { return hash.slice(1); }
        }

        function select(link) {
            if (link === current) return;
            if (current) {
                current.classList.remove(...activeClasses);
                current.classList.add('text-muted-foreground');
                current.removeAttribute('aria-current');
            }
            current = link;
            if (current) {
                current.classList.remove('text-muted-foreground');
                current.classList.add(...activeClasses);
                current.setAttribute('aria-current', 'location');
            }
        }

        const observer = new IntersectionObserver(entries => {
            for (const entry of entries) {
                if (entry.isIntersecting) select(links.get(entry.target.id));
            }
        }, {rootMargin: '-20% 0px -70% 0px'});

        for (const link of toc.querySelectorAll('a')) {
            const id = fragment(link.hash);
            links.set(id, link);
            const heading = document.getElementById(id);
            if (heading && main.contains(heading)) observer.observe(heading);
        }
        const onHashChange = () => select(links.get(fragment(window.location.hash)));
        const onClick = event => {
            const link = event.target.closest('a');
            if (link && !event.metaKey && !event.ctrlKey && !event.shiftKey) select(link);
        };
        onHashChange();
        toc.addEventListener('click', onClick);
        window.addEventListener('hashchange', onHashChange);
        return () => {
            observer.disconnect();
            toc.removeEventListener('click', onClick);
            window.removeEventListener('hashchange', onHashChange);
        };
    }"""
