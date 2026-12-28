Changing an item of a list or dict state var through `self.items.copy()` now updates the page. Before, the change was kept on the backend but never sent.
