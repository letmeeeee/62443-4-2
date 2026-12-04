int pthread_cond_init(void *cond, const void *attr);
void initialize(void *cond) { pthread_cond_init(cond, 0); }
