<script setup>
defineProps({
  model: String,
  sources: Array,
  usage: Object,
})
</script>

<template>
  <div class="mt-3 space-y-2 break-words text-xs text-gray-400">
    <details v-if="sources?.length" class="rounded-lg border border-gray-700 p-2">
      <summary class="cursor-pointer font-semibold">Retrieved excerpts ({{ sources.length }})</summary>
      <ul class="mt-2 space-y-3">
        <li v-for="(source, index) in sources" :key="`${source.document_id}-${index}`">
          <p class="font-medium">{{ source.filename }}</p>
          <p class="mt-1 whitespace-pre-wrap">{{ source.text }}</p>
        </li>
      </ul>
    </details>
    <p v-if="model || usage">
      <span v-if="model">{{ model }}</span>
      <span v-if="model && usage"> · </span>
      <span v-if="usage">{{ usage.total_tokens }} tokens ({{ usage.prompt_tokens }} input, {{ usage.completion_tokens }} output)</span>
    </p>
  </div>
</template>
