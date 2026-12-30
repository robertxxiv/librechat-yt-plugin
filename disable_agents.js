// Takes the YouTube tool out of every saved agent. Run it before you remove the plugin.
// docker exec -i chat-mongodb mongosh --quiet LibreChat < disable_agents.js
const tool = 'get_youtube_transcript_mcp_youtube';
const result = db.agents.updateMany({ tools: tool }, { $pull: { tools: tool, mcpServerNames: 'youtube' } });
print(`changed ${result.modifiedCount}`);
