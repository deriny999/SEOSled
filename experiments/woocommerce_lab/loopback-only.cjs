// Process-local safety guard for the isolated lab. Never change OS settings.
const net = require("node:net");
const original = net.Server.prototype.listen;
net.Server.prototype.listen = function (...args) {
  const first = args[0];
  if (typeof first === "number") {
    if (first !== 19400 && first !== 0) throw new Error("unexpected listener port");
    if (typeof args[1] === "string") {
      if (args[1] !== "127.0.0.1") throw new Error("non-loopback bind rejected");
    } else args.splice(1, 0, "127.0.0.1");
  } else if (first && typeof first === "object" && !first.path) {
    if (first.port !== 19400 && first.port !== 0) throw new Error("unexpected listener port");
    if (first.host && first.host !== "127.0.0.1") throw new Error("non-loopback bind rejected");
    args[0] = {...first, host:"127.0.0.1"};
  } else throw new Error("unexpected listener type");
  return original.apply(this, args);
};
