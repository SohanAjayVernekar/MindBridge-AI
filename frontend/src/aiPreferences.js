const STORAGE_KEY = 'devassist_ai_settings'
const defaults = {
  model: null,
  response_length: 'standard',
  temperature: null,
  memory_turns: 3,
  rag: true,
}

export function loadPreferences() {
  try {
    const value = JSON.parse(localStorage.getItem(STORAGE_KEY))
    if (!value || typeof value !== 'object') return { ...defaults }
    return {
      model: typeof value.model === 'string' && value.model.length <= 100 ? value.model : null,
      response_length: ['short', 'standard', 'long'].includes(value.response_length)
        ? value.response_length : defaults.response_length,
      temperature: Number.isFinite(value.temperature) && value.temperature >= 0 && value.temperature <= 1
        ? value.temperature : null,
      memory_turns: Number.isInteger(value.memory_turns) && value.memory_turns >= 0 && value.memory_turns <= 8
        ? value.memory_turns : defaults.memory_turns,
      rag: typeof value.rag === 'boolean' ? value.rag : defaults.rag,
    }
  } catch {
    return { ...defaults }
  }
}

export function savePreferences(preferences) {
  localStorage.setItem(STORAGE_KEY, JSON.stringify(preferences))
}
