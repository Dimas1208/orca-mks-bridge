// Runs the plugin page script against a fake DOM and prints the fetch() URLs it requested.
// usage: node page_harness.js <script.js> [block-localStorage]
const fs = require("fs");
const vm = require("vm");

const [, , scriptPath, mode] = process.argv;
const calls = [];

// Any property read yields another stub, any call returns a stub: enough to survive top-level DOM setup.
function stub() {
  const target = function () {};
  const special = {
    querySelectorAll: () => [],
    dataset: {},
    style: {},
    classList: {add() {}, remove() {}, toggle() {}, contains: () => false},
    addEventListener: () => {},
    [Symbol.toPrimitive]: () => "",
  };
  return new Proxy(target, {
    get: (_, k) => (k in special ? special[k] : stub()),
    set: () => true,
    apply: () => stub(),
  });
}

const sandbox = {
  document: stub(),
  navigator: {language: "ru-RU"},
  console,
  setInterval: () => 0,
  setTimeout: () => 0,
  clearTimeout: () => {},
  fetch: url => { calls.push(String(url)); return new Promise(() => {}); },
};
sandbox.window = sandbox;
if (mode === "block-localStorage") {
  // what Orca's WebView2 does on Windows: merely reading the property throws
  vm.createContext(sandbox);
  vm.runInContext(`Object.defineProperty(globalThis, "localStorage", {get() {
    const e = new Error("Access is denied for this document."); e.name = "SecurityError"; throw e;
  }})`, sandbox);
} else {
  const mem = {};
  sandbox.localStorage = {getItem: k => (k in mem ? mem[k] : null), setItem: (k, v) => { mem[k] = String(v); }};
}

vm.createContext(sandbox);
try {
  vm.runInContext(fs.readFileSync(scriptPath, "utf8"), sandbox);
} catch (e) {
  console.log(JSON.stringify({error: `${e.name}: ${e.message}`, calls}));
  process.exit(0);
}
console.log(JSON.stringify({error: null, calls}));
