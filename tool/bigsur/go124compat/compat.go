// Copyright (c) Tailscale Inc & contributors
// SPDX-License-Identifier: BSD-3-Clause

// Package go124compat provides equivalents of newer Go APIs for the Big Sur build.
package go124compat

import (
	"errors"
	"sync"
)

func AsType[T error](err error) (T, bool) {
	var v T
	if errors.As(err, &v) {
		return v, true
	}
	var zero T
	return zero, false
}

func Go(wg *sync.WaitGroup, f func()) {
	wg.Add(1)
	go func() {
		defer wg.Done()
		f()
	}()
}
