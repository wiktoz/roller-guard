#ifndef RG_PROTOCOL_H
#define RG_PROTOCOL_H

/*
 * Protokół radiowy Roller Guard, wersja 1: stałe wspólne dla czujnika (C) i bramki (Python).
 * Specyfikacja: docs/02-protokol.md
 *
 * Python ma te same stałe w gateway/proto/constants.py, a test
 * gateway/tests/test_constants.py pilnuje, żeby się nie rozjechały.
 * Format: jedna stała w linii, wartość dziesiętna, 0x.. albo "tekst" (parsuje to też Python).
 */

/* ---------------------------------------------------------------- ramka */
#define RG_VERSION              1
#define RG_NET_ID               0x5A        /* identyfikator instalacji */

#define RG_FRAME_LEN            44          /* każda ramka ma dokładnie tyle bajtów */
#define RG_HDR_LEN              12
#define RG_AAD_LEN              11          /* nagłówek bez pola ttl (ostatni bajt) */
#define RG_PAYLOAD_LEN          24
#define RG_MIC_LEN              8
#define RG_BODY_LEN             18          /* treść wiadomości w ładunku DATA */

#define RG_KEY_LEN              16          /* AES-128 */
#define RG_NONCE_LEN            13          /* nonce AES-CCM */
#define RG_JOIN_NONCE_LEN       8
#define RG_UID_LEN              12          /* UID STM32: 96 bitów */

#define RG_ADDR_GATEWAY         0x0000
#define RG_ADDR_BROADCAST       0xFFFF
#define RG_TTL_DEFAULT          0           /* 0 = ramka bezpośrednia, bez przekazywania */
#define RG_TTL_MAX              2

#define RG_KDF_LABEL            "RG1"
#define RG_KDF_LABEL_LEN        3

/* ---------------------------------------------------------------- klasy ramek (bajt 0, młodsze 4 bity) */
#define RG_CLASS_JOIN_REQ       0
#define RG_CLASS_JOIN_ACK       1
#define RG_CLASS_DATA           2

/* ---------------------------------------------------------------- typy wiadomości DATA */
#define RG_MSG_EVENT            0x01        /* węzeł -> bramka: seria impulsów */
#define RG_MSG_TAMPER           0x02        /* węzeł -> bramka: zmiana stanu obudowy */
#define RG_MSG_STATUS           0x03        /* węzeł -> bramka: odpowiedź na POLL */
#define RG_MSG_ACK              0x10        /* w obie strony: potwierdzenie */
#define RG_MSG_POLL             0x11        /* bramka -> węzeł: odpytanie */
#define RG_MSG_CMD              0x12        /* bramka -> węzeł: komenda */

/* ---------------------------------------------------------------- komendy (RG_MSG_CMD) */
#define RG_CMD_ARM              1
#define RG_CMD_DISARM           2
#define RG_CMD_IDENTIFY         3           /* miganie diodą, arg = liczba sekund */
#define RG_CMD_REKEY            4           /* węzeł wykonuje nowy JOIN */

/* ---------------------------------------------------------------- flagi węzła (bajt flag w ramkach węzła) */
#define RG_NF_ARMED             0x01        /* lokalna logika alarmowa uzbrojona */
#define RG_NF_LOCAL_ALARM       0x02        /* lokalna logika wykryła ruch (zatrzaśnięte do rozbrojenia) */
#define RG_NF_TAMPER            0x04        /* obudowa otwarta */
#define RG_NF_JAMMED            0x08        /* węzeł podejrzewa zagłuszanie */
#define RG_NF_PENDING           0x10        /* węzeł ma niepotwierdzone zdarzenia */
#define RG_NF_RESPONSE          0x20        /* ramka jest odpowiedzią na POLL */

/* ---------------------------------------------------------------- flagi bramki (bajt flag w ramkach bramki) */
#define RG_GF_ARMED             0x01        /* żądany stan uzbrojenia węzła */
#define RG_GF_HOP               0x02        /* bramka skacze po kanałach; JOIN_ACK niesie czas sieci */

/* ---------------------------------------------------------------- zdarzenia */
#define RG_EVENT_MAX_PULSES     6           /* impulsów w jednej ramce EVENT */

/* ---------------------------------------------------------------- czasy */
#define RG_POLL_INTERVAL_S      5           /* odstęp odpytywania jednego węzła (demo) */
#define RG_SUPERVISION_MISSES   3           /* tyle braków odpowiedzi = utrata nadzoru */
#define RG_ACK_TIMEOUT_MS       250         /* węzeł czeka tyle na ACK */
#define RG_REPLY_DELAY_MS       30          /* bramka: odpowiedź najwcześniej tyle po ramce węzła (węzeł przechodzi z nadawania w odbiór) */
#define RG_MAX_RETRIES          3           /* ponowienia zdarzenia, potem zostaje w buforze */
#define RG_TIME_WINDOW_MS       2000        /* dopuszczalna odchyłka znacznika czasu sesji */
#define RG_SESSION_MAX_AGE_S    86400       /* po tym czasie nowa sesja (rotacja klucza) */
#define RG_JOIN_MIN_INTERVAL_MS 2000        /* bramka: najwyżej jeden JOIN węzła na ten czas */

/* --- Skakanie po częstotliwościach (docs/02-protokol.md, rozdz. 8.5) --- */
#define RG_HOP_CHANNELS         5           /* kanały RF_FREQUENCY + (k - 2) * 100 kHz, k = 0..4 */
#define RG_HOP_RENDEZVOUS       2           /* kanał spotkań: JOIN_ACK i praca bez skakania */
#define RG_HOP_SLOT_MS          1000        /* slot czasu sieci: jeden kanał na slot */
#define RG_HOP_GUARD_MS         100         /* bez nadawania bliżej granicy slotu niż tyle */
#define RG_HOP_REPLY_MS         100         /* bramka: zapas na odpowiedź węzła w tym samym slocie */
#define RG_HOP_BURST_STEP_MS    40          /* węzeł: kolejne kopie serii JOIN_REQ co tyle (start-start) */
#define RG_HOP_JOIN_DELAY_MS    30          /* bramka: JOIN_ACK tyle po przewidywanym końcu serii */
#define RG_HOP_MAX_CORR_MS      250         /* węzeł: największa korekta zegara sieci na jedną ramkę */
#define RG_HOP_MAX_DRIFT_PPM    20000       /* węzeł: granica szacowanego tempa zegara (±2 %) */
#define RG_HOP_LABEL            "RGHOP"     /* etykieta bloku AES wyznaczającego kanał */
#define RG_HOP_LABEL_LEN        5

/* ---------------------------------------------------------------- lokalna logika czujnika */
#define RG_PULSE_WINDOW_MS      2000        /* okno lokalnej logiki alarmowej */
#define RG_PULSE_ALARM_COUNT    3           /* tyle impulsów w oknie = ruch */
#define RG_PULSE_GATHER_MS      300         /* cisza po ostatnim impulsie, po której wysyłamy EVENT */

#endif /* RG_PROTOCOL_H */
