const WebSocket = require("ws");

const PORT = Number(process.env.PORT || 8080);
const rooms = new Map();

const wss = new WebSocket.Server({ port: PORT, path: "/signal" });

function leaveRoom(ws) {
  const roomId = ws.roomId;
  if (!roomId || !rooms.has(roomId)) return;
  const peers = rooms.get(roomId);
  peers.delete(ws);
  if (peers.size === 0) {
    rooms.delete(roomId);
  }
}

wss.on("connection", (ws) => {
  ws.on("message", (raw) => {
    let msg;
    try {
      msg = JSON.parse(raw.toString());
    } catch {
      return;
    }

    if (msg.type === "join" && typeof msg.room === "string") {
      leaveRoom(ws);
      ws.roomId = msg.room;
      if (!rooms.has(msg.room)) rooms.set(msg.room, new Set());
      rooms.get(msg.room).add(ws);
      ws.send(JSON.stringify({ type: "joined", room: msg.room, peers: rooms.get(msg.room).size }));
      return;
    }

    if (ws.roomId && rooms.has(ws.roomId)) {
      const payload = JSON.stringify(msg);
      for (const peer of rooms.get(ws.roomId)) {
        if (peer !== ws && peer.readyState === WebSocket.OPEN) {
          peer.send(payload);
        }
      }
    }
  });

  ws.on("close", () => leaveRoom(ws));
  ws.on("error", () => leaveRoom(ws));
});

console.log(`Void signaling listening on :${PORT}/signal`);
