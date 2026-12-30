// Gives saved agents the YouTube tool. Only adds, and running it again changes nothing.
// chat-mongodb is LibreChat's default database container.
// docker exec -i -e AGENTS='First agent,Second agent' chat-mongodb mongosh --quiet LibreChat < enable_agents.js
const names = process.env.AGENTS.split(',');
for (const name of names) {
  const result = db.agents.updateMany(
    { name },
    { $addToSet: { tools: 'get_youtube_transcript_mcp_youtube', mcpServerNames: 'youtube' } },
  );
  print(`${name}: found ${result.matchedCount}, changed ${result.modifiedCount}`);
}
