const TOOL_LABELS: Record<string, string> = {
  get_cp_profiles: 'Coding profiles',
  list_my_repos: 'Repository list',
  get_repo_activity: 'Recent GitHub activity',
  read_file: 'File from a repo',
  check_availability: 'Free times in the calendar',
  book_meeting: 'Booking',
}

export const toolLabel = (name: string) => TOOL_LABELS[name] ?? name.replace(/_/g, ' ')
