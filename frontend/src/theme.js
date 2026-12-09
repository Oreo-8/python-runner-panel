import {ref} from 'vue'

const root = document.documentElement
export const lightTheme = ref(root.dataset.theme === 'light')

export function toggleTheme() {
  lightTheme.value = !lightTheme.value
  root.dataset.theme = lightTheme.value ? 'light' : 'dark'
  try {
    localStorage.setItem('python-runner.theme', root.dataset.theme)
  } catch {
    // The current tab can still switch themes when browser storage is disabled.
  }
}
