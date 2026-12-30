;; SPDX-License-Identifier: LGPL-2.1-or-later
;; axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under LGPL-2.1-or-later.
;;
;; First half of every title script. It runs in neetan-auto, the test runner of
;; Neetan (https://github.com/neetandev/neetan). yardstick.py puts it in front
;; of the script of a title, because the runner cannot include a file into a
;; program. A title script is then one call:
;;
;;   (yard 'floppy
;;     '((boot-device . fdd1) (media . ((floppy 0 "media/t01/1.fdi"))))
;;     '((10 shot) (12 key return) (20 shot)))
;;
;; The first word names the kind of start disk: floppy, sasi (256-byte sectors)
;; or ide (512-byte sectors). Together with the speed word on the command line
;; it decides the machine. Times are emulated seconds since the start.
;;
;; Actions:  shot                 picture and text screen
;;           key NAME [FRAMES]    press one key, 4 frames by default
;;           type "TEXT"          type a text
;;           insert DRIVE "FILE"  put a disk into drive 0 or 1
;;           eject DRIVE
;;           blank DRIVE          put an empty, unformatted 2HD disk into a drive
;;           save DRIVE "NAME.d88"  write the disk of a drive beside the pictures
;;           reset                switch the machine off and on, disks stay

(import (scheme base) (scheme process-context) (scheme write)
        (neetan automation 1) (neetan inspect 1))

(define (yard-speed)
  (let ((words (cdr (command-line))))
    (if (null? words) "normal" (car words))))

(define (yard-model kind speed)
  (cond ((and (eq? kind 'ide) (string=? speed "fast")) 'pc9821ap)
        ((eq? kind 'ide) 'pc9821as)
        ((string=? speed "slow") 'pc9801vx)
        ((string=? speed "fast") 'pc9821as)
        (else 'pc9801ra)))

;; Four digits, so that pictures sort by time.
(define (yard-number n)
  (let ((text (number->string n)))
    (string-append (make-string (max 0 (- 4 (string-length text))) #\0) text)))

(define (yard-wait machine seconds)
  (let ((goal (* seconds 1000000000)))
    (let loop ()
      (when (< (machine-emulated-time-ns machine) goal)
        (run-frames! machine 1)
        (loop)))))

;; A second picture within the same second is 0030_2, which sorts after 0030.
(define yard-names '())

(define (yard-name seconds)
  (let ((first (yard-number (exact (floor seconds)))))
    (let loop ((name first) (count 2))
      (if (member name yard-names)
          (loop (string-append first "_" (number->string count)) (+ count 1))
          (begin (set! yard-names (cons name yard-names)) name)))))

(define (yard-shot machine seconds)
  (when (screen-available? machine)
    (let ((name (yard-name seconds)))
      (save-screenshot! machine (string-append name ".png"))
      (save-text-screen! machine 'display.main (string-append name ".txt"))
      (display "shot ") (display name) (display " ")
      (display (screen-hash machine)) (newline))))

(define (yard-event machine event)
  (let ((seconds (car event)) (action (cadr event)) (more (cddr event)))
    (yard-wait machine seconds)
    (case action
      ((shot) (yard-shot machine seconds))
      ((key) (key-tap! machine (car more)
               (list (cons 'frames (if (null? (cdr more)) 4 (cadr more))))))
      ((type) (type-text! machine (car more) '((frames . 4))))
      ((insert) (media-insert! machine 'floppy (car more) (cadr more)))
      ((eject) (media-eject! machine 'floppy (car more)))
      ((blank) (media-create! machine 'floppy (car more) '|2hd|))
      ((save) (media-save! machine 'floppy (car more) (cadr more)))
      ((reset) (reset! machine 'hard))
      (else (error "unknown action" action)))))

(define (yard kind settings events)
  (let ((model (yard-model kind (yard-speed))))
    (display "model ") (display model) (newline)
    (call-with-machine (cons (cons 'model model) settings)
      (lambda (machine)
        (for-each (lambda (event) (yard-event machine event)) events)
        (display "emulated ")
        (display (/ (round (/ (machine-emulated-time-ns machine) 1e6)) 1e3))
        (newline)
        (display "registers ")
        (write (registers machine 'cpu.main)) (newline)
        (execution-result 'OK)))))
