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
      document.addEventListener("paste", handle_paste);
      return () => document.removeEventListener("paste", handle_paste);
    }

    let attached = new Set();
    const attachTo = (targets) => {
      for (const target of attached) {
        if (!targets.has(target)) {
          target.removeEventListener("paste", handle_paste);
        }
      }
      for (const target of targets) {
        // Does nothing for a target that already has the listener.
        target.addEventListener("paste", handle_paste);
      }
      attached = targets;
    };
    const attachToCurrentTargets = () =>
      attachTo(
        new Set(
          target_ids
            .map((id) => document.getElementById(id))
            .filter((element) => !!element),
        ),
      );

    attachToCurrentTargets();
    // A target can mount later, or be replaced by another element with its id.
    const observer = new MutationObserver(attachToCurrentTargets);
    observer.observe(document.body, {
      attributeFilter: ["id"],
      childList: true,
      subtree: true,
    });

    return () => {
      observer.disconnect();
      attachTo(new Set());
    };
  }, [target_ids]);
}
