import { useEffect, useRef } from "react";

const handle_paste_data = (clipboardData) =>
  new Promise((resolve) => {
    const pasted_data = [];
    const n_items = clipboardData.items.length;
    const extract_data = (item) => {
      const type = item.type;
      if (item.kind === "string") {
        item.getAsString((data) => {
          pasted_data.push([type, data]);
          if (pasted_data.length === n_items) {
            resolve(pasted_data);
          }
        });
      } else if (item.kind === "file") {
        const file = item.getAsFile();
        const reader = new FileReader();
        reader.onload = (e) => {
          pasted_data.push([type, e.target.result]);
          if (pasted_data.length === n_items) {
            resolve(pasted_data);
          }
        };
        if (type.indexOf("text/") === 0) {
          reader.readAsText(file);
        } else {
          reader.readAsDataURL(file);
        }
      }
    };
    for (const item of clipboardData.items) {
      extract_data(item);
    }
  });

export default function usePasteHandler(target_ids, event_actions, on_paste) {
  const onPasteRef = useRef(on_paste);
  const eventActionsRef = useRef(event_actions);

  useEffect(() => {
    onPasteRef.current = on_paste;
  }, [on_paste]);
  useEffect(() => {
    eventActionsRef.current = event_actions;
  }, [event_actions]);

  useEffect(() => {
    const handle_paste = (_ev) => {
      eventActionsRef.current?.preventDefault && _ev.preventDefault();
      eventActionsRef.current?.stopPropagation && _ev.stopPropagation();
      void handle_paste_data(_ev.clipboardData).then((data) => {
        onPasteRef.current(data);
      });
    };

    if (target_ids.length === 0) {
      document.addEventListener("paste", handle_paste, false);
      return () => {
        document.removeEventListener("paste", handle_paste, false);
      };
    }

    const attached = new Set();

    const syncListeners = () => {
      const nextTargets = new Set();
      for (const id of target_ids) {
        const element = document.getElementById(id);
        if (element) {
          nextTargets.add(element);
        }
      }

      for (const target of attached) {
        if (!nextTargets.has(target)) {
          target.removeEventListener("paste", handle_paste, false);
          attached.delete(target);
        }
      }

      for (const target of nextTargets) {
        if (!attached.has(target)) {
          target.addEventListener("paste", handle_paste, false);
          attached.add(target);
        }
      }
    };

    syncListeners();

    const observeRoot = document.body ?? document.documentElement;
    const observer = observeRoot
      ? new MutationObserver(() => {
          syncListeners();
        })
      : null;
    if (observer && observeRoot) {
      observer.observe(observeRoot, {
        childList: true,
        subtree: true,
        attributes: true,
        attributeFilter: ["id"],
      });
    }

    return () => {
      if (observer) {
        observer.disconnect();
      }
      for (const target of attached) {
        target.removeEventListener("paste", handle_paste, false);
      }
      attached.clear();
    };
  }, [target_ids]);
}
