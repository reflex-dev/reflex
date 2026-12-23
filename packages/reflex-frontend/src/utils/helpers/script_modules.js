/**
 * Start loading the modules imported by the app and track their completion.
 * @param {Record<string, () => Promise<Record<string, any>>>} scriptModules Module loaders by Python name.
 * @returns The queue and dispatch operations for these modules.
 */
export function createScriptModules(scriptModules) {
  /**
   * Each JavaScript module the app imports from Python whose load has settled,
   * by the module's Python name: its namespace, or the error it failed with.
   * @type {Record<string, {namespace: Record<string, any>} | {error: any}>}
   */
  const settledScriptModules = {};
  /**
   * The load of each of those modules that has started, by the same name.
   * @type {Record<string, Promise<void>>}
   */
  const scriptModuleLoads = {};

  /**
   * Load a JavaScript module the app imports from Python, once.
   * @param {string} module The module's Python name.
   * @returns {Promise<void>} Resolves once the module has loaded or failed to.
   */
  const loadScriptModule = (module) =>
    (scriptModuleLoads[module] ??= scriptModules[module]().then(
      (namespace) => {
        settledScriptModules[module] = { namespace };
      },
      (error) => {
        settledScriptModules[module] = { error };
      },
    ));

  // Load the app's modules with the page, so that a module call rarely waits for
  // one. An app that imports no module loads nothing. A module that fails to load
  // is reported when one of its functions is called.
  if (typeof window !== "undefined") {
    for (const module of Object.keys(scriptModules)) {
      void loadScriptModule(module);
    }
  }

  /**
   * Get the load a module call waits for before it runs.
   * @param {{name: string, payload: any}} event An event.
   * @returns {Promise<void> | undefined} The load of the module the event calls a
   * function of, while it loads; undefined for any other event.
   */
  const pendingModuleLoad = ({ name, payload }) =>
    name === "_call_js" &&
    Object.hasOwn(scriptModules, payload.module) &&
    !Object.hasOwn(settledScriptModules, payload.module)
      ? loadScriptModule(payload.module)
      : undefined;

  /**
   * Call an exported function of a JavaScript module the app imports from
   * Python, once its module has loaded or failed to. The modules are bundled, so
   * nothing is evaluated: the event names the module and the function, and
   * carries the arguments as JSON.
   *
   * A promise the function returns is not awaited, as a script's is not: it can
   * wait on the user, and the events after the call do not wait for it.
   * @param {{module: string, function: string, args: any[]}} payload The call.
   */
  const callModuleFunction = ({ module, function: name, args }) => {
    if (!Object.hasOwn(scriptModules, module)) {
      throw new TypeError(
        `Cannot call ${module}.${name}: the frontend does not include the JavaScript module ${module}, as when Python first imports it inside an event handler, after the app compiled. Import it at the top of a Python module that the app imports when it loads.`,
      );
    }
    const settled = settledScriptModules[module];
    if ("error" in settled) {
      throw settled.error;
    }
    const fn = settled.namespace[name];
    if (typeof fn !== "function") {
      throw new TypeError(
        `Cannot call ${module}.${name}: the JavaScript module ${module} exports no function named ${name}. Export a function named ${name} from it, or correct the name in Python.`,
      );
    }
    fn(...args);
  };

  return { pendingModuleLoad, callModuleFunction };
}
