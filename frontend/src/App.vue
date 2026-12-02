
<script setup>
import {
  ref,
  computed,
  nextTick,
  onMounted,
  onBeforeUnmount,
  watch
} from 'vue'

import {
  Code2,
  Braces,
  FileStack,
  GitBranch,
  House,
  Library,
  Paperclip,
  Sparkles,
  Layers3,
  Network,
  PanelLeft,
  FileUp,
  ArrowUp,
  Plus,
  Bot,
  User,
  LoaderCircle,
  AlertCircle,
  ArrowDown,
  Download,
  ChevronDown,
  ChevronLeft,
  ChevronRight,
  MessageSquare,
  Trash2,
  Pencil,
  X,
  Copy,
  Check,
  RefreshCw,
  Search,
  Settings,
  Moon,
  Sun,
  Square
} from 'lucide-vue-next'

import DocumentLibrary from './components/DocumentLibrary.vue'
import ChatMarkdown from './components/ChatMarkdown.vue'
import AiSettings from './components/AiSettings.vue'
import ResponseDetails from './components/ResponseDetails.vue'
import ClipboardFallback from './components/ClipboardFallback.vue'
import ChoiceMenu from './components/ChoiceMenu.vue'
import { loadPreferences, savePreferences } from './aiPreferences.js'
import { creationDate, downloadChat, matchesChat } from './chatArchive.js'
import { archiveAnswer, selectAnswerVersion } from './answerVersions.js'
import { CHAT_STORAGE_KEY, readChatArchive, saveChatUpdate } from './chatStorage.js'

const props = defineProps({
  account: Object,
  accountBusy: Boolean,
  accountError: String,
})
const emit = defineEmits(['cover', 'sign-in', 'sign-out'])
const workspaceId = props.account?.id || 'guest'
const storageKey = props.account ? `${CHAT_STORAGE_KEY}:${workspaceId}` : CHAT_STORAGE_KEY

// ==========================================
// APPLICATION STATE
// ==========================================

const chats = ref([])
const activeChatId = ref(null)
const searchQuery = ref('')
const searchInput = ref(null)
const documentLibrary = ref(null)
const draggingFiles = ref(false)
let dragDepth = 0
const question = ref('')
const generating = ref(false)
const error = ref('')

const chatArea = ref(null)
const composer = ref(null)
const showScrollButton = ref(false)
const theme = ref('light')
const workspaceView = ref('chat')
const desktop = window.matchMedia('(min-width: 768px)')
const isDesktop = ref(desktop.matches)
const sidebarOpen = ref(desktop.matches)
const sidebarToggle = ref(null)
const spaceSidebarToggle = ref(null)
const chatHeading = ref(null)
const mobileSidebarClose = ref(null)
const desktopSidebarClose = ref(null)
const toast = ref(null)
const chatDialog = ref(null)
const aiSettings = ref(null)
const clipboardFallback = ref(null)
const preferences = ref(loadPreferences())
const dialogInput = ref(null)
const dialogPanel = ref(null)

const copiedKey = ref('')

let socket = null
let activeRequest = null
let copyTimer = null
let saveTimer = null
let toastTimer = null
let dialogTrigger
let savedChats = new Map()
let storageLoadFailed = false

// ==========================================
// ACTIVE CHAT
// ==========================================

const activeChat = computed(() =>
  chats.value.find(
    chat => chat.id === activeChatId.value
  )
)

const messages = computed(() =>
  activeChat.value?.messages || []
)

const filteredChats = computed(() => {
  const query = searchQuery.value.trim().toLowerCase()
  return query ? chats.value.filter(chat => matchesChat(chat, query)) : chats.value
})

const chatGroups = computed(() => {
  const today = new Date()
  today.setHours(0, 0, 0, 0)
  const yesterday = new Date(today)
  yesterday.setDate(yesterday.getDate() - 1)
  const groups = { Today: [], Yesterday: [], Earlier: [] }
  for (const chat of filteredChats.value) {
    const date = new Date(chat.createdAt)
    groups[date >= today ? 'Today' : date >= yesterday ? 'Yesterday' : 'Earlier'].push(chat)
  }
  return Object.entries(groups).filter(([, entries]) => entries.length)
})

const suggestions = [
  { label: 'Explain Python decorators', icon: Braces },
  { label: 'Write a binary search algorithm', icon: GitBranch },
  { label: 'Explain REST API architecture', icon: Network },
  { label: 'How does RAG work?', icon: Layers3 },
]

function chatPreview(chat) {
  const message = chat.messages.findLast(item => typeof item?.content === 'string' && item.content.trim())
  return message ? message.content.replace(/\s+/g, ' ').trim() : 'Ready for a programming question'
}

async function openDocumentLibrary() {
  workspaceView.value = 'space'
  if (!isDesktop.value) sidebarOpen.value = false
  await nextTick()
  documentLibrary.value?.focusLibrary()
}

async function openChatWorkspace() {
  workspaceView.value = 'chat'
  if (!isDesktop.value) sidebarOpen.value = false
  await nextTick()
  const target = messages.value.length ? chatHeading.value : composer.value
  target?.focus()
}

function clearSearch() {
  searchQuery.value = ''
  searchInput.value?.focus()
}

const exportOptions = [
  { value: 'md', label: 'Markdown', hint: 'Formatted text · .md' },
  { value: 'json', label: 'JSON', hint: 'Structured chat data · .json' },
  { value: 'txt', label: 'Plain text', hint: 'Simple transcript · .txt' },
]

const responseLengthOptions = [
  { value: 'short', label: 'Short', hint: 'A concise answer' },
  { value: 'standard', label: 'Standard', hint: 'A balanced response' },
  { value: 'long', label: 'Detailed', hint: 'More explanation and examples' },
]

function exportConversation(format) {
  if (format && activeChat.value) {
    downloadChat(activeChat.value, format)
    notify('Conversation download started.')
  }
}

function notify(message, isError = false) {
  clearTimeout(toastTimer)
  toast.value = { message, isError }
  toastTimer = setTimeout(() => { toast.value = null }, 3500)
}

function changePreferences(value) {
  preferences.value = value
  try {
    savePreferences(value)
    notify('AI settings saved.')
  } catch {
    notify('Settings applied for this session. Browser storage is unavailable.', true)
  }
}

function setTheme(value) {
  theme.value = value
  document.documentElement.dataset.theme = value
  try {
    localStorage.setItem('devassist_theme', value)
  } catch {
    notify('Unable to save the theme preference.', true)
  }
}

function onViewportChange(event) {
  isDesktop.value = event.matches
  sidebarOpen.value = event.matches
}

function closeMobileSidebar() {
  if (isDesktop.value) return
  sidebarOpen.value = false
  nextTick(() => (workspaceView.value === 'chat' ? sidebarToggle.value : spaceSidebarToggle.value)?.focus())
}

async function toggleSidebar() {
  sidebarOpen.value = !sidebarOpen.value
  await nextTick()
  const focusTarget = !sidebarOpen.value
    ? workspaceView.value === 'chat' ? sidebarToggle.value : spaceSidebarToggle.value
    : isDesktop.value ? desktopSidebarClose.value : mobileSidebarClose.value
  focusTarget?.focus()
}

// ==========================================
// DIALOG STATE
// ==========================================

const dialogType = ref('')
const dialogText = ref('')
const targetChatId = ref(null)
const targetMessageIndex = ref(-1)

const targetChat = computed(() =>
  chats.value.find(
    chat => chat.id === targetChatId.value
  )
)

const dialogTitle = computed(() => {
  switch (dialogType.value) {
    case 'rename':
      return 'Rename conversation'

    case 'delete':
      return 'Delete conversation?'

    case 'edit':
      return 'Edit message'

    case 'regenerate':
      return 'Regenerate response?'

    default:
      return ''
  }
})

// ==========================================
// SAVE CHAT HISTORY
// ==========================================

function restoreMissingSelection() {
  if (!activeChat.value) activeChatId.value = chats.value[0]?.id || null
}

function applyChatArchive(archive, localChat, recovering = false) {
  const previous = new Map(chats.value.map(chat => [chat.id, chat]))
  const current = new Map(archive.chats.map(chat => [chat.id, JSON.stringify(chat)]))
  chats.value = archive.chats.map(chat => {
    if (chat.id === localChat?.id) return localChat
    if (current.get(chat.id) === savedChats.get(chat.id) && previous.has(chat.id)) {
      return previous.get(chat.id)
    }
    if (recovering) {
      for (const message of chat.messages) {
        if (message?.pending) {
          message.pending = false
          message.failed = true
          message.content ||= 'Response interrupted.'
        }
      }
    }
    return chat
  })
  savedChats = current
  restoreMissingSelection()
}

function saveChats({ chat, deletedId } = {}) {
  clearTimeout(saveTimer)
  saveTimer = null
  try {
    // Refuse to overwrite an unrecognized archive even when the UI is usable.
    const archive = readChatArchive(undefined, storageKey)
    if (deletedId) archive.chats = archive.chats.filter(item => item.id !== deletedId)
    const result = chat && saveChatUpdate(archive, chat, savedChats.get(chat.id), () => crypto.randomUUID())
    const branched = result && result.id !== chat.id
    archive.activeChatId = branched && activeChatId.value === chat.id ? result.id : activeChatId.value
    if (!archive.chats.some(item => item.id === archive.activeChatId)) {
      archive.activeChatId = archive.chats[0]?.id || null
    }
    localStorage.setItem(storageKey, JSON.stringify(archive))
    storageLoadFailed = false
    if (branched) {
      const { id, title, createdAt, parentChatId } = result
      Object.assign(chat, { id, title, createdAt, parentChatId })
      activeChatId.value = archive.activeChatId
      notify('Another tab changed this chat. Your work was saved in a separate branch.')
    }
    applyChatArchive(archive, result === chat || branched ? chat : null)
  } catch {
    error.value = 'Unable to save chat history. Existing browser data has not been replaced.'
  }
}

function savePartialResponse() {
  if (saveTimer === null) saveTimer = setTimeout(flushPartialResponse, 400)
}

function flushPartialResponse() {
  if (saveTimer !== null && activeRequest) saveChats({ chat: activeRequest.chat })
}

function synchronizeChatHistory(event) {
  if (event.key !== storageKey || generating.value || dialogType.value || storageLoadFailed) return
  try {
    applyChatArchive(readChatArchive(undefined, storageKey))
  } catch {
    error.value = 'Unable to read updated chat history from another tab.'
  }
}

function formatMessageTime(value) {
  return new Date(value).toLocaleString([], { dateStyle: 'medium', timeStyle: 'short' })
}

// ==========================================
// LOAD CHAT HISTORY
// ==========================================

function loadChats() {
  try {
    const archive = readChatArchive(undefined, storageKey)
    activeChatId.value = archive.activeChatId
    applyChatArchive(archive, null, true)
  } catch {
    storageLoadFailed = true
    error.value = 'Unable to load saved chats. Existing browser data will be preserved.'
  }
}

// ==========================================
// CREATE NEW CHAT
// ==========================================

function newChat() {
  if (generating.value) return

  if (
    activeChat.value &&
    messages.value.length === 0
  ) {
    question.value = ''
    return
  }

  const chat = {
    id: crypto.randomUUID(),
    title: 'New Chat',
    createdAt: Date.now(),
    messages: []
  }

  chats.value.unshift(chat)

  activeChatId.value = chat.id
  question.value = ''
  error.value = ''

  saveChats({ chat })
}

// ==========================================
// SWITCH CHAT
// ==========================================

function selectChat(id) {
  if (generating.value) return

  activeChatId.value = id
  question.value = ''
  error.value = ''

  saveChats()
  scrollToBottom()
  closeMobileSidebar()
}

// ==========================================
// CUSTOM DIALOGS
// ==========================================

async function openDialog(
  type,
  chatId,
  text = '',
  index = -1
) {
  if (generating.value) return

  dialogTrigger = document.activeElement
  dialogType.value = type
  dialogText.value = text
  targetChatId.value = chatId
  targetMessageIndex.value = index

  await nextTick()
  chatDialog.value?.showModal()

  if (dialogInput.value) {
    dialogInput.value.focus()
    dialogInput.value.select()
  } else {
    dialogPanel.value?.focus()
  }
}

function closeDialog() {
  chatDialog.value?.close()
  dialogType.value = ''
  dialogText.value = ''
  targetChatId.value = null
  targetMessageIndex.value = -1
  dialogTrigger?.focus()
}

// ==========================================
// RENAME CHAT
// ==========================================

function renameChat(chat) {
  openDialog(
    'rename',
    chat.id,
    chat.title
  )
}

function saveRename() {
  const title = dialogText.value.trim()

  if (!title || !targetChat.value) return

  targetChat.value.title = title.slice(0, 100)

  saveChats({ chat: targetChat.value })
  closeDialog()
}

// ==========================================
// DELETE CHAT
// ==========================================

function deleteChat(id) {
  openDialog('delete', id)
}

function confirmDelete() {
  if (generating.value) return

  const id = targetChatId.value

  chats.value = chats.value.filter(
    chat => chat.id !== id
  )

  if (activeChatId.value === id) {
    activeChatId.value =
      chats.value[0]?.id || null

    question.value = ''
  }

  closeDialog()

  saveChats({ deletedId: id })

  if (chats.value.length === 0) {
    newChat()
  }

  scrollToBottom()
}

// ==========================================
// COPY ENTIRE MESSAGE
// ==========================================

async function copyResponse(content, index, event) {
  const key = `${activeChatId.value}-${index}`
  const trigger = event.currentTarget
  try {
    await navigator.clipboard.writeText(
      content
    )

    copiedKey.value = key
    notify('Message copied.')

    clearTimeout(copyTimer)

    copyTimer = setTimeout(() => {
      copiedKey.value = ''
    }, 1800)

  } catch {
    showCopyFallback(content, trigger)
  }
}

function showCopyFallback(content, trigger) {
  clipboardFallback.value?.open(content, trigger)
}

function isCopied(index) {
  return copiedKey.value ===
    `${activeChatId.value}-${index}`
}

// ==========================================
// AUTO SCROLL
// ==========================================

async function scrollToBottom() {
  await nextTick()

  if (chatArea.value) {
    chatArea.value.scrollTop =
      chatArea.value.scrollHeight
  }
}

function trackScroll() {
  const area = chatArea.value
  showScrollButton.value = area.scrollHeight - area.scrollTop - area.clientHeight > 100
}

function resizeComposer() {
  if (!composer.value) return
  composer.value.style.height = 'auto'
  composer.value.style.height = `${Math.min(composer.value.scrollHeight, 180)}px`
}

watch(question, resizeComposer, { flush: 'post' })

// ==========================================
// CONVERSATION MEMORY
// ==========================================

function getConversationHistory(
  chatMessages
) {
  if (!preferences.value.memory_turns) return []
  const history = []

  for (let i = 0; i + 1 < chatMessages.length; i += 1) {
    const user = chatMessages[i]
    const assistant = chatMessages[i + 1]

    if (
      user.role === 'user' &&
      user.content.trim() &&
      assistant.role === 'assistant' &&
      assistant.content.trim() &&
      !assistant.failed &&
      !assistant.pending &&
      !assistant.stopped
    ) {
      history.push({
        role: 'user',
        content: user.content.slice(0, 2000)
      })

      history.push({
        role: 'assistant',
        content: assistant.content.slice(0, 2000)
      })
    }
  }

  return history.slice(-2 * preferences.value.memory_turns)
}

// ==========================================
// FINISH GENERATION
// ==========================================

function finishGeneration(
  request,
  message = '',
  stopped = false
) {
  if (activeRequest !== request) return

  const assistant = request.assistant
  const connection = request.connection

  activeRequest = null
  socket = null

  generating.value = false
  assistant.pending = false

  if (stopped) {
    assistant.stopped = true

    if (!assistant.content) {
      assistant.content = 'Generation stopped.'
    }
  }

  if (message) {
    assistant.failed = true
    error.value = message

    if (!assistant.content) {
      assistant.content = message
    }
  }

  if (
    !assistant.content &&
    !stopped &&
    !message
  ) {
    assistant.failed = true
    assistant.content =
      'No response received. Please regenerate.'
  }

  if (connection) {
    connection.close()
  }

  saveChats({ chat: request.chat })
  if (!showScrollButton.value) scrollToBottom()
}

// ==========================================
// GENERATE AI RESPONSE
// ==========================================

function generateAnswer(
  chat,
  text,
  history,
  versions = []
) {
  if (generating.value) return

  error.value = ''

  chat.messages.push({
    role: 'assistant',
    content: '',
    pending: true,
    failed: false,
    stopped: false,
    createdAt: Date.now(),
    ...(versions.length ? { versions, versionIndex: versions.length } : {})
  })

  const assistant =
    chat.messages[chat.messages.length - 1]

  generating.value = true

  const request = {
    assistant,
    connection: null,
    chat
  }

  activeRequest = request

  const options = { ...preferences.value, metadata: true }
  saveChats({ chat })
  scrollToBottom()

  const protocol =
    window.location.protocol === 'https:'
      ? 'wss:'
      : 'ws:'

  try {
    const connection = new WebSocket(
      `${protocol}//${window.location.host}/ws/chat`
    )

    socket = connection
    request.connection = connection

    // Send question and conversation history

    connection.onopen = () => {
      if (activeRequest !== request) return

      connection.send(
        JSON.stringify({
          message: text,
          history,
          options,
          workspace_id: workspaceId,
        })
      )
    }

    // Receive response tokens

    connection.onmessage = (event) => {
      if (activeRequest !== request) return

      try {
        const data = JSON.parse(event.data)

        if (data.status === 'streaming') {
          assistant.content += data.token || ''
          savePartialResponse()
          if (!showScrollButton.value) scrollToBottom()
        }

        else if (data.status === 'done') {
          finishGeneration(request)
        }

        else if (data.status === 'metadata') {
          if (typeof data.model === 'string') assistant.model = data.model
          if (Array.isArray(data.sources)) assistant.sources = data.sources
          if (data.usage) assistant.usage = data.usage
        }

        else if (data.status === 'error') {
          finishGeneration(
            request,
            data.message ||
            'Unable to generate response.'
          )
        }

      } catch {
        finishGeneration(
          request,
          'Invalid backend response.'
        )
      }
    }

    // Handle connection failure

    connection.onerror = () => {
      finishGeneration(
        request,
        'Unable to connect to the backend.'
      )
    }

    // Handle unexpected disconnection

    connection.onclose = () => {
      if (activeRequest === request) {
        finishGeneration(
          request,
          'Connection closed unexpectedly.'
        )
      }
    }

  } catch {
    finishGeneration(
      request,
      'Unable to create WebSocket connection.'
    )
  }
}

// ==========================================
// SEND MESSAGE
// ==========================================

function sendMessage() {
  const text = question.value.trim()

  if (!text || generating.value) return

  if (!activeChat.value) {
    newChat()
  }

  const chat = activeChat.value

  if (!chat) return

  const history = getConversationHistory(
    chat.messages
  )

  // Generate chat title from first question

  if (
    chat.messages.length === 0 &&
    chat.title === 'New Chat'
  ) {
    chat.title = text
      .replace(/\s+/g, ' ')
      .slice(0, 40)
  }

  chat.messages.push({
    role: 'user',
    content: text,
    createdAt: Date.now()
  })

  question.value = ''

  generateAnswer(
    chat,
    text,
    history
  )
}

// ==========================================
// STOP GENERATION
// ==========================================

function stopGeneration() {
  if (!activeRequest) return

  finishGeneration(
    activeRequest,
    '',
    true
  )
}

// ==========================================
// REGENERATE RESPONSE
// ==========================================

function regenerateResponse(index) {
  if (generating.value) return

  const chat = activeChat.value

  if (!chat || index < 1) return

  if (
    chat.messages[index]?.role !== 'assistant' ||
    chat.messages[index - 1]?.role !== 'user'
  ) {
    return
  }

  // Keep later messages intact by branching from an earlier answer.

  if (index < chat.messages.length - 1) {
    openDialog(
      'regenerate',
      chat.id,
      '',
      index
    )

    return
  }

  performRegeneration(chat, index)
}

function makeBranch(chat, length) {
  const branch = {
    id: crypto.randomUUID(),
    title: `${chat.title.slice(0, 90)} (branch)`,
    createdAt: Date.now(),
    parentChatId: chat.id,
    messages: JSON.parse(JSON.stringify(chat.messages.slice(0, length))),
  }
  chats.value.unshift(branch)
  activeChatId.value = branch.id
  return activeChat.value
}

function changeAnswerVersion(index, offset) {
  const message = messages.value[index]
  const version = (message.versionIndex ?? 0) + offset
  messages.value[index] = selectAnswerVersion(message, version)
  saveChats({ chat: activeChat.value })
}

function performRegeneration(chat, index) {
  if (generating.value) return

  const userMessage = chat.messages[index - 1]

  if (!userMessage) return

  const text = userMessage.content

  const history = getConversationHistory(
    chat.messages.slice(0, index - 1)
  )

  const versions = archiveAnswer(chat.messages[index])
  chat.messages.splice(index)

  generateAnswer(
    chat,
    text,
    history,
    versions
  )
}

function confirmRegeneration() {
  const chat = targetChat.value
  const index = targetMessageIndex.value

  closeDialog()

  if (chat) {
    performRegeneration(makeBranch(chat, index + 1), index)
  }
}

// ==========================================
// EDIT USER MESSAGE
// ==========================================

function editMessage(index) {
  if (generating.value) return

  const message = messages.value[index]

  if (!message || message.role !== 'user') {
    return
  }

  openDialog(
    'edit',
    activeChatId.value,
    message.content,
    index
  )
}

function saveEditedMessage() {
  if (generating.value) return

  const text = dialogText.value.trim()
  const chat = targetChat.value
  const index = targetMessageIndex.value

  if (!text || !chat || index < 0) return

  if (chat.messages[index]?.role !== 'user') {
    return
  }

  const branch = makeBranch(chat, index)
  const history = getConversationHistory(branch.messages)
  branch.messages.push({ role: 'user', content: text, createdAt: Date.now() })

  closeDialog()

  generateAnswer(
    branch,
    text,
    history
  )
}

// ==========================================
// DOCUMENT UPLOAD
// ==========================================

function isFileDrag(event) {
  return event.dataTransfer?.types.includes('Files')
}

function onDragEnter(event) {
  if (!isFileDrag(event)) return
  event.preventDefault()
  dragDepth += 1
  draggingFiles.value = true
}

function onDragOver(event) {
  if (!isFileDrag(event)) return
  event.preventDefault()
  event.dataTransfer.dropEffect = 'copy'
}

function onDragLeave(event) {
  if (!isFileDrag(event)) return
  dragDepth = Math.max(0, dragDepth - 1)
  draggingFiles.value = dragDepth > 0
}

function onDrop(event) {
  if (!isFileDrag(event)) return
  event.preventDefault()
  dragDepth = 0
  draggingFiles.value = false
  documentLibrary.value?.uploadFiles(event.dataTransfer.files)
}

// ==========================================
// KEYBOARD SHORTCUTS
// ==========================================

function handleKeydown(event) {
  if (
    event.key !== 'Enter' ||
    event.isComposing
  ) {
    return
  }

  // Shift + Enter creates a new line

  if (event.shiftKey) return

  // Enter sends message

  event.preventDefault()

  if (
    !generating.value &&
    question.value.trim()
  ) {
    sendMessage()
  }
}

// ==========================================
// COMPONENT CLEANUP
// ==========================================

onMounted(() => {
  window.addEventListener('pagehide', flushPartialResponse)
  window.addEventListener('storage', synchronizeChatHistory)
  desktop.addEventListener('change', onViewportChange)
  try {
    if (localStorage.getItem('devassist_theme') === 'dark') theme.value = 'dark'
  } catch {
    // The default theme remains available when storage is blocked.
  }
  document.documentElement.dataset.theme = theme.value
})

onBeforeUnmount(() => {
  window.removeEventListener('pagehide', flushPartialResponse)
  window.removeEventListener('storage', synchronizeChatHistory)
  desktop.removeEventListener('change', onViewportChange)
  clearTimeout(toastTimer)
  clearTimeout(copyTimer)

  if (activeRequest) {
    stopGeneration()
  } else if (socket) {
    socket.close()
    socket = null
  }

  flushPartialResponse()
})

// ==========================================
// INITIALIZE APPLICATION
// ==========================================

loadChats()

if (chats.value.length === 0) {
  newChat()
}

scrollToBottom()
</script>


<template>

  <!-- MAIN APPLICATION -->

  <div class="workspace"
       @keydown.esc="sidebarOpen && closeMobileSidebar()"
       @dragenter="onDragEnter" @dragover="onDragOver" @dragleave="onDragLeave" @drop="onDrop">

    <div v-if="draggingFiles" class="pointer-events-none absolute inset-2 z-40 grid place-items-center rounded-2xl border-2 border-dashed border-blue-400 bg-[#0d1117]/95 text-blue-200">
      <div class="flex flex-col items-center gap-3">
        <FileUp :size="38" />
        <p class="text-xl font-semibold">Drop documents to upload</p>
        <p class="text-sm">PDF, TXT or Markdown · Under 5 MB per file</p>
      </div>
    </div>

    <header class="desktop-bar">
      <button type="button" class="action-button" aria-label="Toggle sidebar" title="Toggle sidebar"
              aria-controls="devassist-sidebar" :aria-expanded="sidebarOpen" @click="toggleSidebar">
        <PanelLeft :size="16" />
      </button>
      <nav class="workspace-tabs" aria-label="Workspace">
        <button type="button" aria-label="Chat" :aria-current="workspaceView === 'chat' ? 'page' : undefined"
                @click="openChatWorkspace"><House :size="15" /> Chat</button>
        <button type="button" aria-label="Space" :aria-current="workspaceView === 'space' ? 'page' : undefined"
                @click="openDocumentLibrary"><FileStack :size="15" /> Space</button>
      </nav>
      <button type="button" class="desktop-bar-path" title="Back to cover page" @click="emit('cover')">MindBridge AI Workspace</button>
    </header>

    <!-- ================================== -->
    <!-- SIDEBAR -->
    <!-- ================================== -->

    <button v-if="sidebarOpen" type="button" class="absolute inset-0 z-10 bg-black/40 md:hidden"
            tabindex="-1" aria-hidden="true" @click="closeMobileSidebar"></button>

    <aside id="devassist-sidebar" v-show="sidebarOpen" class="workspace-sidebar"
           :aria-label="workspaceView === 'chat' ? 'Chat sidebar' : 'Space sidebar'">

      <!-- LOGO -->

      <div class="sidebar-heading">
        <div class="sidebar-brand">
          <span><Code2 :size="19" aria-hidden="true" /></span>
          <strong>{{ workspaceView === 'chat' ? 'Chat' : 'Space' }}</strong>
        </div>

        <button ref="mobileSidebarClose" type="button" class="action-button mobile-sidebar-close" title="Close sidebar" aria-label="Close sidebar"
                @click="closeMobileSidebar"><X :size="19" /></button>
        <button ref="desktopSidebarClose" type="button" class="action-button desktop-sidebar-close"
                aria-label="Collapse chat sidebar" title="Collapse chat sidebar" @click="toggleSidebar">
          <PanelLeft :size="18" />
        </button>

      </div>

      <!-- NEW CHAT -->

      <template v-if="workspaceView === 'chat'">
      <button
        type="button"
        @click="newChat(); closeMobileSidebar()"
        :disabled="generating"
        class="new-chat-button"
      >
        <span class="new-chat-icon"><Plus :size="16" aria-hidden="true" /></span>
        <span>New Chat</span>
      </button>

      <!-- CHAT HISTORY -->

      <div class="history-search">
        <Search :size="16" class="shrink-0" aria-hidden="true" />
        <input ref="searchInput" v-model="searchQuery" type="text" aria-label="Search chat history"
               placeholder="Search chats…" class="min-w-0 flex-1 py-2 text-sm outline-none"
               @keydown.esc.stop="clearSearch" />
        <button v-if="searchQuery" type="button" class="action-button" title="Clear search" aria-label="Clear search"
                @click="clearSearch"><X :size="15" /></button>
      </div>

      <section class="history-list" aria-label="Chat history">

        <p v-if="!filteredChats.length" role="status" class="history-empty">
          No conversations match your search.
        </p>

        <section v-for="[group, entries] in chatGroups" :key="group" class="history-group">
          <h2>{{ group }}</h2>
          <article v-for="chat in entries" :key="chat.id" class="history-card"
                   :class="{ 'history-card-active': activeChatId === chat.id }">

            <button
              @click="selectChat(chat.id)"
              :disabled="generating"
              :title="`${chat.title} — ${chatPreview(chat)}`"
              :aria-label="chat.title"
              :aria-current="activeChatId === chat.id ? 'true' : undefined"
              class="history-card-open"
            >
              <span class="history-card-icon"><MessageSquare :size="13" aria-hidden="true" /></span>
              <span class="min-w-0">
                <span class="block truncate font-semibold">{{ chat.title }}</span>
              </span>
            </button>
            <div class="history-card-actions">
              <button type="button" :disabled="generating" title="Rename chat" aria-label="Rename chat"
                      class="action-button" @click="renameChat(chat)"><Pencil :size="15" /></button>
              <button type="button" :disabled="generating" title="Delete chat" aria-label="Delete chat"
                      class="action-button hover:text-red-400" @click="deleteChat(chat.id)"><Trash2 :size="15" /></button>
            </div>
          </article>
        </section>

      </section>

      <!-- ================================== -->
      <!-- DOCUMENT UPLOAD -->
      <!-- ================================== -->

      </template>
      <template v-else>
        <button type="button" class="sidebar-space-link sidebar-space-current" @click="documentLibrary?.showAll()">
          <FileStack :size="16" /><span>All documents</span><span class="sidebar-file-count">{{ documentLibrary?.documentCount ?? 0 }}</span>
        </button>
        <button type="button" class="sidebar-space-link" @click="openChatWorkspace">
          <House :size="16" /><span>Back to chat</span>
        </button>
        <div class="space-sidebar-summary">
          <h2 class="history-label">Library</h2>
          <p>Local files indexed for retrieval in your conversations.</p>
          <p>{{ documentLibrary?.chunkCount ?? 0 }} indexed chunks</p>
        </div>
      </template>

      <!-- SIDEBAR FOOTER -->

      <footer class="sidebar-footer" aria-label="Workspace status">
        <div class="sidebar-footer-heading">
          <span class="sidebar-footer-mark"><Code2 :size="16" aria-hidden="true" /></span>
          <div class="sidebar-footer-name">
            <strong>MindBridge AI</strong>
            <span>Groq + FAISS</span>
          </div>
          <span class="sidebar-footer-version">v1.4</span>
        </div>
        <div class="sidebar-footer-status">
          <span title="Chat history is saved in this browser"><Check :size="12" aria-hidden="true" /> Saved chats</span>
          <span :class="{ 'memory-enabled': preferences.memory_turns > 0 }">
            <i aria-hidden="true"></i> Memory {{ preferences.memory_turns ? 'on' : 'off' }}
          </span>
        </div>
        <div class="sidebar-account">
          <span :title="account?.name">{{ account?.name || 'Guest workspace' }}</span>
          <button v-if="account" type="button" :disabled="accountBusy" @click="emit('sign-out')">Sign out</button>
          <button v-else type="button" @click="emit('sign-in')">Sign in</button>
        </div>
        <button type="button" class="sidebar-cover" @click="emit('cover')">Back to cover page</button>
        <p v-if="accountError" class="sidebar-account-error" role="alert">{{ accountError }}</p>
      </footer>

    </aside>

    <!-- ================================== -->
    <!-- MAIN CHAT AREA -->
    <!-- ================================== -->

    <main v-show="workspaceView === 'chat'" class="workspace-main chat-workspace"
          :class="{ 'workspace-new-chat': !messages.length }" :inert="sidebarOpen && !isDesktop">

      <!-- HEADER -->

      <header class="workspace-header">

        <button v-show="!sidebarOpen" ref="sidebarToggle" type="button" class="action-button shrink-0"
                :data-tooltip="sidebarOpen ? 'Collapse sidebar' : 'Open sidebar'"
                :aria-label="sidebarOpen ? 'Collapse sidebar' : 'Open sidebar'"
                aria-controls="devassist-sidebar" :aria-expanded="sidebarOpen" @click="toggleSidebar">
          <PanelLeft :size="19" />
        </button>
        <button v-if="!sidebarOpen" type="button" class="action-button" title="New conversation" aria-label="New conversation"
                :disabled="generating" @click="newChat()"><Plus :size="19" /></button>

        <div class="header-title">
          <button type="button" class="model-pill" aria-label="AI settings" @click="aiSettings.open()">
            <span class="model-mark"><Sparkles :size="13" aria-hidden="true" /></span>
            <span>{{ preferences.model || 'MindBridge AI' }}</span>
            <ChevronDown :size="14" aria-hidden="true" />
          </button>
          <h2 v-show="messages.length" ref="chatHeading" tabindex="-1" :title="activeChat?.title">{{ activeChat?.title || 'MindBridge AI' }}</h2>
        </div>

        <div class="header-actions">
          <div class="header-utilities" role="group" aria-label="Workspace tools">
            <button type="button" class="action-button" title="Show document library"
                    aria-label="Show document library" @click="openDocumentLibrary"><FileStack :size="16" /></button>
            <button type="button" class="action-button" :data-tooltip="`Switch to ${theme === 'dark' ? 'light' : 'dark'} theme`"
                    :aria-label="`Switch to ${theme === 'dark' ? 'light' : 'dark'} theme`"
                    @click="setTheme(theme === 'dark' ? 'light' : 'dark')">
              <Sun v-if="theme === 'dark'" :size="16" />
              <Moon v-else :size="16" />
            </button>
          </div>

          <button v-if="sidebarOpen" type="button" class="header-new-chat" :disabled="generating" @click="newChat()">
            <Plus :size="15" /><span>New chat</span>
          </button>

          <ChoiceMenu v-if="activeChat" class="header-export" label="Export conversation" text="Export"
                      align="end" :options="exportOptions" @choose="exportConversation">
            <template #icon><Download :size="14" class="choice-leading-icon" aria-hidden="true" /></template>
          </ChoiceMenu>
          <div class="header-status" role="group" aria-label="Chat status">
            <span :data-enabled="preferences.rag"><i aria-hidden="true"></i> RAG {{ preferences.rag ? 'on' : 'off' }}</span>
            <span :data-enabled="preferences.memory_turns > 0"><i aria-hidden="true"></i> Memory {{ preferences.memory_turns ? 'on' : 'off' }}</span>
          </div>

        </div>

      </header>

      <div class="workspace-content">
      <!-- ================================== -->
      <!-- CHAT MESSAGES -->
      <!-- ================================== -->

      <div
        ref="chatArea"
        @scroll="trackScroll"
        class="conversation-scroll flex-1 overflow-y-auto"
      >

        <!-- WELCOME SCREEN -->

        <div
          v-if="messages.length === 0"
          class="workspace-welcome"
        >
          <div class="welcome-orb" aria-hidden="true"></div>
          <h1>Welcome to MindBridge AI.<br /><span>What are we building today?</span></h1>
        </div>

        <!-- MESSAGE HISTORY -->

        <div class="conversation-thread">

          <div
            v-for="(message, index) in messages"
            :key="`${activeChatId}-${index}`"
            class="message-row"
            :class="{ 'message-row-user': message.role === 'user' }"
          >

            <!-- AVATAR -->

            <div
              class="message-avatar"
              :class="message.role === 'user' ? 'avatar-user' : 'avatar-assistant'"
            >

              <User
                v-if="message.role === 'user'"
                :size="20"
              />

              <Bot v-else :size="20" />

            </div>

            <!-- MESSAGE CONTENT -->

            <div class="message-body">

              <p class="mb-2 font-semibold">

                {{ message.role === 'user'
                  ? 'You'
                  : 'MindBridge AI'
                }}
                <time v-if="message.createdAt" :datetime="creationDate(message.createdAt)"
                      class="ml-2 text-xs font-normal text-gray-400">
                  {{ formatMessageTime(message.createdAt) }}
                </time>

              </p>

              <!-- USER MESSAGE -->

              <div
                v-if="message.role === 'user'"
                class="user-bubble"
              >

                {{ message.content }}

              </div>

              <!-- AI RESPONSE -->

              <ChatMarkdown
                v-else-if="message.content"
                :content="message.content"
                :pending="message.pending"
                @notice="notify"
                @copy-fallback="showCopyFallback"
              />

              <!-- LOADING INDICATOR -->

              <div
                v-else-if="message.pending"
                class="flex items-center
                       gap-2 text-gray-400"
              >

                <LoaderCircle
                  :size="18"
                  class="animate-spin"
                />

                Generating response...

              </div>

              <!-- STREAMING INDICATOR -->

              <div
                v-if="message.pending && message.content"
                class="mt-3 flex items-center
                       gap-2 text-xs text-gray-500"
              >

                <LoaderCircle
                  :size="14"
                  class="animate-spin"
                />

                Generating...

              </div>

              <!-- STOPPED RESPONSE -->

              <p
                v-if="message.stopped"
                class="mt-2 text-xs text-yellow-400"
              >

                Generation stopped.

              </p>

              <!-- FAILED RESPONSE -->

              <p
                v-if="message.failed"
                class="mt-2 text-xs text-red-400"
              >

                Response incomplete or failed.

              </p>

              <ResponseDetails
                v-if="!message.pending && (message.model || message.usage || message.sources?.length)"
                :model="message.model" :usage="message.usage"
                :sources="message.content?.trim() === 'I am DevAssist, designed only for programming assistance.' ? [] : message.sources"
              />

              <!-- ================================== -->
              <!-- MESSAGE ACTION BUTTONS -->
              <!-- ================================== -->

              <div class="mt-2 flex flex-wrap items-center gap-1">

                <!-- COPY MESSAGE -->

                <button
                  v-if="message.content && !message.pending"
                  @click="copyResponse(message.content, index, $event)"
                  class="action-button"
                  :title="isCopied(index)
                    ? 'Copied!'
                    : 'Copy message'"
                  aria-label="Copy message"
                >

                  <Check
                    v-if="isCopied(index)"
                    :size="17"
                    class="text-green-400"
                  />

                  <Copy v-else :size="17" />

                </button>

                <!-- EDIT USER MESSAGE -->

                <button
                  v-if="message.role === 'user'"
                  @click="editMessage(index)"
                  :disabled="generating"
                  class="action-button"
                  data-tooltip="Edit message"
                  aria-label="Edit message"
                >

                  <Pencil :size="17" />

                </button>

                <!-- REGENERATE AI RESPONSE -->

                <button
                  v-if="
                    message.role === 'assistant' &&
                    !message.pending
                  "
                  @click="regenerateResponse(index)"
                  :disabled="generating"
                  class="action-button"
                  :data-tooltip="message.failed ? 'Retry response' : 'Regenerate response'"
                  :aria-label="message.failed ? 'Retry response' : 'Regenerate response'"
                >

                  <RefreshCw :size="17" />

                </button>

                <div v-if="message.versions?.length" class="flex items-center gap-1 text-xs text-gray-400">
                  <button type="button" class="action-button" title="Previous answer version" aria-label="Previous answer version"
                          :disabled="generating || !message.versionIndex" @click="changeAnswerVersion(index, -1)">
                    <ChevronLeft :size="16" />
                  </button>
                  <span aria-live="polite">{{ message.versionIndex + 1 }} / {{ message.versions.length + 1 }}</span>
                  <button type="button" class="action-button" title="Next answer version" aria-label="Next answer version"
                          :disabled="generating || message.versionIndex === message.versions.length" @click="changeAnswerVersion(index, 1)">
                    <ChevronRight :size="16" />
                  </button>
                </div>

                <!-- COPY SUCCESS LABEL -->

                <span
                  v-if="isCopied(index)"
                  class="text-xs text-green-400"
                >

                  Copied!

                </span>

              </div>

            </div>

          </div>

        </div>

      </div>

      <!-- ================================== -->
      <!-- ERROR MESSAGE -->
      <!-- ================================== -->

      <div
        v-if="error"
        class="mx-6 mb-2 flex items-center
               gap-2 rounded-lg border
               border-red-900 bg-red-950/40
               p-3 text-sm text-red-300"
      >

        <AlertCircle
          :size="18"
          class="shrink-0"
        />

        {{ error }}

        <button
          class="ml-auto"
          @click="error = ''"
        >
          Dismiss
        </button>

      </div>

      <!-- ================================== -->
      <!-- MESSAGE INPUT -->
      <!-- ================================== -->

      <div class="composer-region">
        <button v-if="showScrollButton" type="button" class="scroll-latest"
                title="Scroll to bottom" aria-label="Scroll to bottom" @click="scrollToBottom">
          <ArrowDown :size="18" />
        </button>

        <div class="composer-inner">
          <div v-if="!messages.length" class="prompt-grid" aria-label="Suggested programming questions">
            <button v-for="{ label, icon } in suggestions" :key="label" type="button"
                    class="prompt-card" @click="question = label; sendMessage()">
              <component :is="icon" :size="16" aria-hidden="true" />
              <span>{{ label }}</span>
            </button>
          </div>
          <p v-if="documentLibrary?.progress" class="composer-upload-status" role="status">{{ documentLibrary.progress }}</p>
          <button v-else-if="documentLibrary?.errorCount" type="button" class="composer-upload-status" @click="openDocumentLibrary">
            View document errors ({{ documentLibrary.errorCount }})
          </button>
          <div class="composer-frame">
            <div class="composer-input">
              <Sparkles :size="17" aria-hidden="true" />
              <textarea ref="composer" v-model="question" @keydown="handleKeydown" aria-label="Programming question"
                        placeholder="Ask a programming question or paste a code snippet…"
                        rows="1" maxlength="12000"></textarea>
            </div>
            <div class="composer-toolbar">
              <button type="button" class="composer-chip composer-attach" title="Attach a document"
                      aria-label="Attach a document" @click="documentLibrary?.openPicker()"><Paperclip :size="16" /></button>
              <ChoiceMenu class="composer-length" label="Response length" placement="above"
                          :options="responseLengthOptions" :selected="preferences.response_length"
                          @choose="changePreferences({ ...preferences, response_length: $event })" />
              <button type="button" class="composer-chip" :aria-pressed="preferences.rag"
                      @click="changePreferences({ ...preferences, rag: !preferences.rag })">
                <Library :size="15" /> <span>Use documents</span>
              </button>
              <button v-if="generating" type="button" class="send-control stop-control" title="Stop generation"
                      aria-label="Stop generation" @click="stopGeneration"><Square :size="16" fill="currentColor" /></button>
              <button v-else type="button" class="send-control" title="Send message" aria-label="Send message"
                      :disabled="!question.trim()" @click="sendMessage"><ArrowUp :size="21" /></button>
            </div>
          </div>
          <div class="composer-footnote">
            <span>Enter to send · Shift + Enter for new line</span>
             <span>MindBridge AI is designed exclusively for programming assistance.</span>
          </div>
        </div>

      </div>
      </div>

    </main>

    <main v-show="workspaceView === 'space'" class="workspace-main space-workspace" :inert="sidebarOpen && !isDesktop">
      <header class="workspace-header space-header">
        <button v-show="!sidebarOpen" ref="spaceSidebarToggle" type="button" class="action-button"
                aria-label="Open Space sidebar" title="Open sidebar" aria-controls="devassist-sidebar"
                :aria-expanded="sidebarOpen" @click="toggleSidebar"><PanelLeft :size="19" /></button>
        <div class="header-title"><h2>Space</h2></div>
        <button type="button" class="action-button" aria-label="Back to chat" title="Back to chat"
                @click="openChatWorkspace"><MessageSquare :size="19" /></button>
        <button type="button" class="action-button" aria-label="Space settings" title="AI settings"
                @click="aiSettings.open()"><Settings :size="19" /></button>
      </header>
      <div class="space-content">
        <DocumentLibrary ref="documentLibrary" :workspace-id="workspaceId" />
      </div>
    </main>

  </div>

  <AiSettings ref="aiSettings" :preferences="preferences" @save="changePreferences" />
  <ClipboardFallback ref="clipboardFallback" />

  <!-- ================================== -->
  <!-- CUSTOM DIALOG SYSTEM -->
  <!-- ================================== -->

  <Teleport to="body">

    <dialog
      v-if="dialogType"
      ref="chatDialog"
      class="devassist-dialog m-auto max-h-[95dvh] w-[calc(100%-2rem)] rounded-2xl"
      :class="dialogType === 'edit' ? 'max-w-2xl' : 'max-w-md'"
      :aria-label="dialogTitle"
      @click.self="closeDialog"
      @cancel.prevent="closeDialog"
    >

      <div
        ref="dialogPanel"
        tabindex="-1"
        class="p-6 outline-none"
      >

        <!-- DIALOG HEADER -->

        <div class="mb-5 flex items-center
                    justify-between gap-3">

          <div class="flex items-center gap-3">

            <Trash2
              v-if="dialogType === 'delete'"
              :size="23"
              class="text-red-400"
            />

            <RefreshCw
              v-else-if="dialogType === 'regenerate'"
              :size="23"
              class="text-blue-400"
            />

            <Pencil
              v-else
              :size="23"
              class="text-blue-400"
            />

            <h2 class="text-xl font-bold">
              {{ dialogTitle }}
            </h2>

          </div>

          <button
            @click="closeDialog"
            aria-label="Close dialog"
            class="action-button"
          >
            <X :size="20" />
          </button>

        </div>

        <!-- ================================== -->
        <!-- RENAME DIALOG -->
        <!-- ================================== -->

        <template v-if="dialogType === 'rename'">

          <p class="mb-4 text-sm text-gray-400">

            Enter a new name for this conversation.

          </p>

          <input
            ref="dialogInput"
            v-model="dialogText"
            @keydown.enter.prevent="saveRename"
            type="text"
            maxlength="100"
            placeholder="Enter conversation name"
            aria-label="Conversation name"
            class="dialog-input"
          />

          <p class="mt-2 text-right
                    text-xs text-gray-500">

            {{ dialogText.length }}/100

          </p>

          <div class="dialog-buttons">

            <button
              @click="closeDialog"
              class="cancel-button"
            >
              Cancel
            </button>

            <button
              @click="saveRename"
              :disabled="!dialogText.trim()"
              class="primary-button"
            >
              Save Changes
            </button>

          </div>

        </template>

        <!-- ================================== -->
        <!-- DELETE DIALOG -->
        <!-- ================================== -->

        <template v-else-if="dialogType === 'delete'">

          <p class="text-sm text-gray-300">

            Are you sure you want to delete

            <strong class="break-words text-white">

              "{{ targetChat?.title }}"

            </strong>?

          </p>

          <p class="mt-3 text-sm text-gray-400">

            This action cannot be undone.

          </p>

          <div class="dialog-buttons">

            <button
              @click="closeDialog"
              class="cancel-button"
            >
              Cancel
            </button>

            <button
              @click="confirmDelete"
              class="danger-button"
            >
              Delete Chat
            </button>

          </div>

        </template>

        <!-- ================================== -->
        <!-- EDIT MESSAGE DIALOG -->
        <!-- ================================== -->

        <template v-else-if="dialogType === 'edit'">

          <p class="mb-4 text-sm text-gray-400">

            Modify your question and generate
            a new AI response.

          </p>

          <textarea
            ref="dialogInput"
            v-model="dialogText"
            rows="8"
            aria-label="Edit message"
            class="dialog-input resize-y"
            placeholder="Edit your question..."
          ></textarea>

          <p class="mt-3 text-xs text-yellow-400">

            This starts a branch from the edited message. The original conversation is kept.

          </p>

          <div class="dialog-buttons">

            <button
              @click="closeDialog"
              class="cancel-button"
            >
              Cancel
            </button>

            <button
              @click="saveEditedMessage"
              :disabled="!dialogText.trim()"
              class="primary-button"
            >
              Save & Generate
            </button>

          </div>

        </template>

        <!-- ================================== -->
        <!-- REGENERATE DIALOG -->
        <!-- ================================== -->

        <template v-else-if="dialogType === 'regenerate'">

          <p class="text-sm text-gray-300">

            Generate a new answer to this question?

          </p>

          <p class="mt-3 text-sm text-yellow-400">

            The new answer will be generated in a branch, keeping the original conversation and later messages.

          </p>

          <div class="dialog-buttons">

            <button
              @click="closeDialog"
              class="cancel-button"
            >
              Cancel
            </button>

            <button
              @click="confirmRegeneration"
              class="primary-button"
            >
              Regenerate
            </button>

          </div>

        </template>

      </div>

    </dialog>

    <Transition name="toast">
      <div v-if="toast" class="devassist-toast fixed bottom-5 right-5 z-50 flex max-w-[90vw] items-center gap-3 rounded-xl border p-3 shadow-lg"
           :role="toast.isError ? 'alert' : 'status'">
        <span>{{ toast.message }}</span>
        <button type="button" class="action-button" title="Dismiss notification" aria-label="Dismiss notification"
                @click="toast = null"><X :size="16" /></button>
      </div>
    </Transition>
  </Teleport>

</template>


<style>

/* ========================================== */
/* MARKDOWN STYLING */
/* ========================================== */

.markdown-content {
  line-height: 1.8;
  color: #d1d5db;
  overflow-wrap: anywhere;
}

.markdown-content p {
  margin: 10px 0;
}

.markdown-content h1,
.markdown-content h2,
.markdown-content h3,
.markdown-content h4 {
  font-weight: 700;
  margin: 22px 0 12px;
  color: #ffffff;
}

.markdown-content h1 {
  font-size: 26px;
}

.markdown-content h2 {
  font-size: 22px;
}

.markdown-content h3 {
  font-size: 18px;
}

.markdown-content h4 {
  font-size: 16px;
}

.markdown-content ul {
  list-style: disc;
  padding-left: 26px;
}

.markdown-content ol {
  list-style: decimal;
  padding-left: 26px;
}

.markdown-content li {
  margin: 6px 0;
}

.markdown-content strong {
  color: #ffffff;
  font-weight: 700;
}

/* ========================================== */
/* CODE BLOCKS */
/* ========================================== */

.markdown-content pre {
  overflow-x: auto;
  padding: 18px 20px;
  background: #0d1117;
  line-height: 1.7;
}

.markdown-content pre code {
  background: transparent;
  padding: 0;
  font-size: 0.875rem;
  tab-size: 4;
}

.markdown-content :not(pre) > code {
  background: #262e38;
  padding: 3px 6px;
  border-radius: 4px;
  color: #93c5fd;
}

.code-container {
  overflow: hidden;
  margin: 18px 0;
  border: 1px solid #343b49;
  border-radius: 12px;
  background: #0d1117;
  box-shadow: 0 8px 24px rgb(0 0 0 / 12%);
}

.code-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  min-height: 44px;
  border-bottom: 1px solid #303744;
  background: linear-gradient(180deg, #202632, #1a1f29);
  padding: 7px 12px 7px 16px;
  color: #aab4c5;
  font-size: 0.75rem;
}

.code-header > span {
  overflow: hidden;
  color: #c7d0df;
  font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.code-actions {
  display: flex;
  flex-shrink: 0;
  flex-wrap: wrap;
  justify-content: flex-end;
  gap: 5px;
}

.code-actions button {
  min-height: 29px;
  border: 1px solid transparent;
  border-radius: 6px;
  background: transparent;
  padding: 4px 8px;
  color: #c4ccda;
  font-size: 0.72rem;
  transition: background-color 140ms ease, border-color 140ms ease, color 140ms ease;
}

.code-actions button:hover:not(:disabled) {
  border-color: #3a4556;
  background: #2a3240;
  color: #fff;
}

.code-actions button:focus-visible {
  outline: 2px solid #8b7cff;
  outline-offset: 2px;
}

.code-actions button:disabled {
  cursor: wait;
  opacity: 0.55;
}

@media (max-width: 560px) {
  .code-header {
    align-items: flex-start;
    flex-direction: column;
    gap: 5px;
  }

  .code-actions {
    justify-content: flex-start;
    width: 100%;
  }

  .markdown-content pre {
    padding: 14px;
  }
}

@media (prefers-reduced-motion: reduce) {
  .code-actions button { transition: none; }
}

/* ========================================== */
/* MARKDOWN TABLES */
/* ========================================== */

.markdown-content table {
  width: 100%;
  border-collapse: collapse;
  margin: 0;
}

.markdown-table {
  margin: 15px 0;
  overflow-x: auto;
  border-radius: 8px;
}

.markdown-content tbody tr:nth-child(even) {
  background: rgb(125 138 153 / 8%);
}

.markdown-content .katex-display {
  overflow-x: auto;
  overflow-y: hidden;
  padding: 4px 0;
}
.markdown-content th,
.markdown-content td {
  border: 1px solid #374151;
  padding: 10px;
  text-align: left;
}

.markdown-content th {
  background: #21262d;
}

/* ========================================== */
/* LINKS AND BLOCKQUOTES */
/* ========================================== */

.markdown-content blockquote {
  border-left: 3px solid #3b82f6;
  padding-left: 15px;
  color: #9ca3af;
}

.markdown-content a {
  color: #60a5fa;
  text-decoration: underline;
}

.markdown-content hr {
  margin: 20px 0;
  border-color: #374151;
}

/* ========================================== */
/* MESSAGE ACTION BUTTONS */
/* ========================================== */

.action-button {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  padding: 8px;
  border-radius: 7px;
  color: #9ca3af;
  transition: background-color 0.2s,
              color 0.2s;
}

.action-button:hover:not(:disabled) {
  background: #30363d;
  color: #ffffff;
}

/* ========================================== */
/* CUSTOM DIALOGS */
/* ========================================== */

.dialog-input {
  width: 100%;
  padding: 12px;
  background: #0d1117;
  border: 1px solid #4b5563;
  border-radius: 8px;
  color: #ffffff;
  outline: none;
}

.dialog-input:focus {
  border-color: #3b82f6;
}

.dialog-buttons {
  display: flex;
  justify-content: flex-end;
  gap: 12px;
  margin-top: 24px;
}

.cancel-button {
  padding: 10px 16px;
  border: 1px solid #4b5563;
  border-radius: 8px;
}

.cancel-button:hover {
  background: #21262d;
}

.primary-button {
  padding: 10px 16px;
  background: #2563eb;
  border-radius: 8px;
  color: white;
}

.primary-button:hover:not(:disabled) {
  background: #1d4ed8;
}

.danger-button {
  padding: 10px 16px;
  background: #dc2626;
  border-radius: 8px;
  color: white;
}

.danger-button:hover {
  background: #b91c1c;
}

/* ========================================== */
/* SCROLLBAR */
/* ========================================== */

::-webkit-scrollbar {
  width: 7px;
  height: 7px;
}

::-webkit-scrollbar-thumb {
  background: #374151;
  border-radius: 10px;
}

::-webkit-scrollbar-thumb:hover {
  background: #4b5563;
}

/* ========================================== */
/* BUTTONS */
/* ========================================== */

button:not(:disabled) {
  cursor: pointer;
}

button:disabled {
  cursor: not-allowed;
  opacity: 0.5;
}

</style>
