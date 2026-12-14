#ifndef RG_SELFTEST_H
#define RG_SELFTEST_H

/*
 * Samotest przy starcie: sprzętowa kryptografia (wektory RFC) i protokół (wektory wygenerowane
 * przez gateway/proto, common/rg_test_vectors.h). Wynik każdego kroku idzie na konsolę.
 * Czujnik z nieudanym samotestem nie nadaje (rozbieżność C/Python = brak łączności albo dziura).
 */

#include <stdbool.h>

bool rg_selftest_run(void);

/* Pomiar czasu operacji kryptograficznych (do dokumentacji budżetu czasu). */
void rg_selftest_benchmark(void);

#endif /* RG_SELFTEST_H */
