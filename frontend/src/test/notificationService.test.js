import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest'

describe('notificationService', () => {
  let notificationService

  beforeEach(async () => {
    vi.restoreAllMocks()
    vi.resetModules()
    notificationService = await import('../services/notificationService.js')
  })

  describe('isNotificationSupported', () => {
    it('returns true when Notification API exists', () => {
      vi.stubGlobal('Notification', class MockNotification {})
      const mod = notificationService
      expect(mod.isNotificationSupported()).toBe(true)
    })

    it('returns false when Notification API is undefined', () => {
      vi.stubGlobal('Notification', undefined)
      expect(notificationService.isNotificationSupported()).toBe(false)
    })
  })

  describe('getPermissionState', () => {
    it('returns current Notification.permission value', () => {
      vi.stubGlobal('Notification', { permission: 'granted' })
      expect(notificationService.getPermissionState()).toBe('granted')
    })

    it('returns denied when permission is denied', () => {
      vi.stubGlobal('Notification', { permission: 'denied' })
      expect(notificationService.getPermissionState()).toBe('denied')
    })

    it('returns default when Notification is not supported', () => {
      vi.stubGlobal('Notification', undefined)
      expect(notificationService.getPermissionState()).toBe('default')
    })
  })

  describe('requestPermission', () => {
    it('calls Notification.requestPermission and returns result', async () => {
      const requestPermission = vi.fn().mockResolvedValue('granted')
      vi.stubGlobal('Notification', { permission: 'default', requestPermission })

      const result = await notificationService.requestPermission()
      expect(requestPermission).toHaveBeenCalledOnce()
      expect(result).toBe('granted')
    })

    it('returns denied when user denies', async () => {
      const requestPermission = vi.fn().mockResolvedValue('denied')
      vi.stubGlobal('Notification', { permission: 'default', requestPermission })

      const result = await notificationService.requestPermission()
      expect(result).toBe('denied')
    })

    it('returns default when Notification is not supported', async () => {
      vi.stubGlobal('Notification', undefined)
      const result = await notificationService.requestPermission()
      expect(result).toBe('default')
    })
  })

  describe('showTaskNotification', () => {
    let MockNotification

    beforeEach(() => {
      MockNotification = vi.fn()
      MockNotification.permission = 'granted'
      MockNotification.requestPermission = vi.fn()
      vi.stubGlobal('Notification', MockNotification)
    })

    it('creates notification when document is hidden and permission is granted', () => {
      Object.defineProperty(document, 'hidden', { value: true, configurable: true })

      notificationService.showTaskNotification('completed', 'Task finished successfully')

      expect(MockNotification).toHaveBeenCalledOnce()
      const [title, options] = MockNotification.mock.calls[0]
      expect(title).toContain('completed')
      expect(options.body).toBe('Task finished successfully')
    })

    it('does not create notification when document is visible', () => {
      Object.defineProperty(document, 'hidden', { value: false, configurable: true })

      notificationService.showTaskNotification('completed', 'Task finished')

      expect(MockNotification).not.toHaveBeenCalled()
    })

    it('does not create notification when permission is not granted', () => {
      MockNotification.permission = 'denied'
      Object.defineProperty(document, 'hidden', { value: true, configurable: true })

      notificationService.showTaskNotification('completed', 'Task finished')

      expect(MockNotification).not.toHaveBeenCalled()
    })

    it('does not create notification when Notification is not supported', () => {
      vi.stubGlobal('Notification', undefined)
      Object.defineProperty(document, 'hidden', { value: true, configurable: true })

      notificationService.showTaskNotification('completed', 'Task finished')
      // no error thrown, graceful no-op
    })

    it('uses appropriate title for failed state', () => {
      Object.defineProperty(document, 'hidden', { value: true, configurable: true })

      notificationService.showTaskNotification('failed', 'Something went wrong')

      const [title] = MockNotification.mock.calls[0]
      expect(title).toContain('failed')
    })

    it('uses appropriate title for input-required state', () => {
      Object.defineProperty(document, 'hidden', { value: true, configurable: true })

      notificationService.showTaskNotification('input-required', 'Need more info')

      const [title] = MockNotification.mock.calls[0]
      expect(title).toContain('input')
    })

    it('truncates long body text', () => {
      Object.defineProperty(document, 'hidden', { value: true, configurable: true })

      const longText = 'A'.repeat(300)
      notificationService.showTaskNotification('completed', longText)

      const [, options] = MockNotification.mock.calls[0]
      expect(options.body.length).toBeLessThanOrEqual(200)
    })

    it('sets onclick to focus the window', () => {
      Object.defineProperty(document, 'hidden', { value: true, configurable: true })
      const mockFocus = vi.fn()
      vi.stubGlobal('focus', mockFocus)

      notificationService.showTaskNotification('completed', 'Done')

      const instance = MockNotification.mock.instances[0]
      expect(instance.onclick).toBeTypeOf('function')

      instance.onclick()
      expect(mockFocus).toHaveBeenCalled()
    })
  })

  afterEach(() => {
    Object.defineProperty(document, 'hidden', { value: false, configurable: true })
  })
})
