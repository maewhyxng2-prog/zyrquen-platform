#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <stdint.h>
#include <math.h>
#include <time.h>
#include <vulkan/vulkan.h>
#define SEQ_T 34
#define CAP 256
#define LAYERS 28
enum {
    S_X_ALL = 0, S_X = 196608, S_H = 197376, S_QKV = 198144,
    S_Q = 198144, S_K = 198912, S_V = 199680, S_ATTN = 200448,
    S_O = 201216, S_X1 = 201984, S_GATEUP = 202752, S_GATE = 202752,
    S_UP = 204800, S_ACT = 206848, S_DOWN = 208896,
    S_LOGITS = 209664, S_LOGITS_ALL = 210432, ACT_FLOATS = 277000
};
static const int IDS[SEQ_T] = {256,100,101,102,32,97,100,100,40,97,44,32,98,41,58,10,
                               32,32,32,32,114,101,116,117,114,110,32,97,32,43,32,98,10,10};
static VkDevice dev;
static VkPhysicalDevice phys;
static void die(const char *m) { fprintf(stderr, "FAIL %s\n", m); exit(1); }
static double now_ms(void) {
    struct timespec ts; clock_gettime(CLOCK_MONOTONIC, &ts);
    return ts.tv_sec * 1000.0 + ts.tv_nsec / 1e6;
}
typedef struct { VkBuffer buf; VkDeviceMemory mem; void *mapped; size_t size; } Buffer;
static uint32_t mem_type(uint32_t bits) {
    VkPhysicalDeviceMemoryProperties mp;
    vkGetPhysicalDeviceMemoryProperties(phys, &mp);
    VkMemoryPropertyFlags want = VK_MEMORY_PROPERTY_HOST_VISIBLE_BIT |
                                 VK_MEMORY_PROPERTY_HOST_COHERENT_BIT;
    for (uint32_t i = 0; i < mp.memoryTypeCount; i++)
        if ((bits & (1u << i)) && (mp.memoryTypes[i].propertyFlags & want) == want) return i;
    die("memory type"); return 0;
}
static void make_buffer(size_t size, Buffer *b) {
    b->size = size;
    VkBufferCreateInfo bi = {VK_STRUCTURE_TYPE_BUFFER_CREATE_INFO};
    bi.size = size; bi.usage = VK_BUFFER_USAGE_STORAGE_BUFFER_BIT;
    bi.sharingMode = VK_SHARING_MODE_EXCLUSIVE;
    if (vkCreateBuffer(dev, &bi, NULL, &b->buf)) die("create buffer");
    VkMemoryRequirements req; vkGetBufferMemoryRequirements(dev, b->buf, &req);
    VkMemoryAllocateInfo ai = {VK_STRUCTURE_TYPE_MEMORY_ALLOCATE_INFO};
    ai.allocationSize = req.size; ai.memoryTypeIndex = mem_type(req.memoryTypeBits);
    if (vkAllocateMemory(dev, &ai, NULL, &b->mem)) die("alloc memory");
    vkBindBufferMemory(dev, b->buf, b->mem, 0);
    vkMapMemory(dev, b->mem, 0, size, 0, &b->mapped);
    memset(b->mapped, 0, size);
}
static void destroy_buffer(Buffer *b) {
    if (b->mapped) vkUnmapMemory(dev, b->mem);
    if (b->buf) vkDestroyBuffer(dev, b->buf, NULL);
    if (b->mem) vkFreeMemory(dev, b->mem, NULL);
    b->mapped = NULL;
    b->buf = VK_NULL_HANDLE;
    b->mem = VK_NULL_HANDLE;
}
static void read_into(const char *dir, const char *name, void *dst, size_t size) {
    char path[1024]; snprintf(path, sizeof(path), "%s/%s", dir, name);
    FILE *f = fopen(path, "rb"); if (!f) die(path);
    if (fread(dst, 1, size, f) != size) die("short read");
    fclose(f);
}
static void make_layout(int nbind, uint32_t push_bytes,
                        VkDescriptorSetLayout *dl, VkPipelineLayout *pl) {
    VkDescriptorSetLayoutBinding binds[5];
    for (int i = 0; i < nbind; i++)
        binds[i] = (VkDescriptorSetLayoutBinding){i, VK_DESCRIPTOR_TYPE_STORAGE_BUFFER, 1,
                                                  VK_SHADER_STAGE_COMPUTE_BIT, NULL};
    VkDescriptorSetLayoutCreateInfo dlci = {VK_STRUCTURE_TYPE_DESCRIPTOR_SET_LAYOUT_CREATE_INFO};
    dlci.bindingCount = nbind; dlci.pBindings = binds;
    vkCreateDescriptorSetLayout(dev, &dlci, NULL, dl);
    VkPushConstantRange pcr = {VK_SHADER_STAGE_COMPUTE_BIT, 0, push_bytes};
    VkPipelineLayoutCreateInfo plci = {VK_STRUCTURE_TYPE_PIPELINE_LAYOUT_CREATE_INFO};
    plci.setLayoutCount = 1; plci.pSetLayouts = dl;
    plci.pushConstantRangeCount = 1; plci.pPushConstantRanges = &pcr;
    vkCreatePipelineLayout(dev, &plci, NULL, pl);
}
static VkPipeline make_pipeline(const char *path, VkPipelineLayout layout) {
    FILE *f = fopen(path, "rb"); if (!f) die(path);
    fseek(f, 0, SEEK_END); long size = ftell(f); fseek(f, 0, SEEK_SET);
    void *code = malloc(size);
    if (fread(code, 1, size, f) != (size_t)size) die("shader read");
    fclose(f);
    VkShaderModuleCreateInfo smci = {VK_STRUCTURE_TYPE_SHADER_MODULE_CREATE_INFO};
    smci.codeSize = size; smci.pCode = code;
    VkShaderModule shader; vkCreateShaderModule(dev, &smci, NULL, &shader);
    VkPipelineShaderStageCreateInfo stage = {VK_STRUCTURE_TYPE_PIPELINE_SHADER_STAGE_CREATE_INFO};
    stage.stage = VK_SHADER_STAGE_COMPUTE_BIT; stage.module = shader; stage.pName = "main";
    VkComputePipelineCreateInfo cpci = {VK_STRUCTURE_TYPE_COMPUTE_PIPELINE_CREATE_INFO};
    cpci.stage = stage; cpci.layout = layout;
    VkPipeline pipe;
    if (vkCreateComputePipelines(dev, VK_NULL_HANDLE, 1, &cpci, NULL, &pipe)) die("pipeline");
    vkDestroyShaderModule(dev, shader, NULL);
    free(code);
    return pipe;
}
static void write_set(VkDescriptorSet set, int n, Buffer **bufs,
                      VkDeviceSize *offsets, VkDeviceSize *ranges) {
    VkDescriptorBufferInfo infos[5]; VkWriteDescriptorSet writes[5];
    for (int i = 0; i < n; i++) {
        infos[i] = (VkDescriptorBufferInfo){bufs[i]->buf, offsets[i], ranges[i]};
        writes[i] = (VkWriteDescriptorSet){VK_STRUCTURE_TYPE_WRITE_DESCRIPTOR_SET};
        writes[i].dstSet = set; writes[i].dstBinding = i; writes[i].descriptorCount = 1;
        writes[i].descriptorType = VK_DESCRIPTOR_TYPE_STORAGE_BUFFER;
        writes[i].pBufferInfo = &infos[i];
    }
    vkUpdateDescriptorSets(dev, n, writes, 0, NULL);
}
static VkPipelineLayout matvec_layout, elem_layout, attn_layout;
static VkPipeline matvec_pipe, elem_pipe, attn_pipe;
static VkDescriptorSet matvec_sets[LAYERS * 4 + 1], elem_set, attn_sets[LAYERS];
static void barrier(VkCommandBuffer cmd) {
    VkMemoryBarrier b = {VK_STRUCTURE_TYPE_MEMORY_BARRIER};
    b.srcAccessMask = VK_ACCESS_SHADER_WRITE_BIT;
    b.dstAccessMask = VK_ACCESS_SHADER_READ_BIT | VK_ACCESS_SHADER_WRITE_BIT;
    vkCmdPipelineBarrier(cmd, VK_PIPELINE_STAGE_COMPUTE_SHADER_BIT,
                         VK_PIPELINE_STAGE_COMPUTE_SHADER_BIT, 0, 1, &b, 0, NULL, 0, NULL);
}
static void dispatch_matvec(VkCommandBuffer cmd, int idx, uint32_t rows,
                            uint32_t cols, uint32_t woffset_elements) {
    uint32_t pc[3] = {rows, cols, woffset_elements / 2};
    vkCmdBindPipeline(cmd, VK_PIPELINE_BIND_POINT_COMPUTE, matvec_pipe);
    vkCmdBindDescriptorSets(cmd, VK_PIPELINE_BIND_POINT_COMPUTE, matvec_layout,
                            0, 1, &matvec_sets[idx], 0, NULL);
    vkCmdPushConstants(cmd, matvec_layout, VK_SHADER_STAGE_COMPUTE_BIT, 0, 12, pc);
    vkCmdDispatch(cmd, (rows + 3) / 4, 1, 1);
    barrier(cmd);
}
static void dispatch_elem(VkCommandBuffer cmd, uint32_t mode, uint32_t n,
                          uint32_t a, uint32_t b, uint32_t dst, uint32_t normoff) {
    uint32_t pc[6] = {mode, n, a, b, dst, normoff};
    vkCmdBindPipeline(cmd, VK_PIPELINE_BIND_POINT_COMPUTE, elem_pipe);
    vkCmdBindDescriptorSets(cmd, VK_PIPELINE_BIND_POINT_COMPUTE, elem_layout,
                            0, 1, &elem_set, 0, NULL);
    vkCmdPushConstants(cmd, elem_layout, VK_SHADER_STAGE_COMPUTE_BIT, 0, 24, pc);
    vkCmdDispatch(cmd, mode == 0 ? 1 : (n + 255) / 256, 1, 1);
    barrier(cmd);
}
static void dispatch_attn(VkCommandBuffer cmd, int layer, uint32_t mode, uint32_t pos) {
    uint32_t pc[7] = {mode, pos, CAP, S_Q, S_K, S_V, S_ATTN};
    vkCmdBindPipeline(cmd, VK_PIPELINE_BIND_POINT_COMPUTE, attn_pipe);
    vkCmdBindDescriptorSets(cmd, VK_PIPELINE_BIND_POINT_COMPUTE, attn_layout,
                            0, 1, &attn_sets[layer], 0, NULL);
    vkCmdPushConstants(cmd, attn_layout, VK_SHADER_STAGE_COMPUTE_BIT, 0, 28, pc);
    vkCmdDispatch(cmd, 6, 1, 1);
    barrier(cmd);
}
static int argmax258(float *x) {
    int best = 0;
    for (int i = 1; i < 258; i++) if (x[i] > x[best]) best = i;
    return best;
}
int main(int argc, char **argv) {
    if (argc < 7) die("usage: model_decode matvec.spv elem.spv attn.spv model_dir seq_dir reps");
    int reps = atoi(argv[6]);
    int prompt_len = SEQ_T;
    int prompt_ids[CAP];
    memcpy(prompt_ids, IDS, sizeof(IDS));
    if (argc > 7) {
        FILE *pf = fopen(argv[7], "rb");
        if (!pf) die(argv[7]);
        prompt_len = (int)fread(prompt_ids, 4, CAP, pf);
        fclose(pf);
    }
    printf("PROMPT_LEN %d\n", prompt_len);
    VkApplicationInfo app = {VK_STRUCTURE_TYPE_APPLICATION_INFO};
    app.apiVersion = VK_API_VERSION_1_3;
    VkInstanceCreateInfo ici = {VK_STRUCTURE_TYPE_INSTANCE_CREATE_INFO};
    ici.pApplicationInfo = &app;
    VkInstance inst; if (vkCreateInstance(&ici, NULL, &inst)) die("instance");
    uint32_t ndev = 0; vkEnumeratePhysicalDevices(inst, &ndev, NULL);
    VkPhysicalDevice *devs = malloc(ndev * sizeof(*devs));
    vkEnumeratePhysicalDevices(inst, &ndev, devs);
    phys = devs[0];
    for (uint32_t i = 0; i < ndev; i++) {
        VkPhysicalDeviceProperties pr; vkGetPhysicalDeviceProperties(devs[i], &pr);
        if (pr.deviceType == VK_PHYSICAL_DEVICE_TYPE_INTEGRATED_GPU) { phys = devs[i]; break; }
    }
    VkPhysicalDeviceProperties props; vkGetPhysicalDeviceProperties(phys, &props);
    printf("DEVICE %s type=%d\n", props.deviceName, props.deviceType);
    uint32_t nq = 0; vkGetPhysicalDeviceQueueFamilyProperties(phys, &nq, NULL);
    VkQueueFamilyProperties *qf = malloc(nq * sizeof(*qf));
    vkGetPhysicalDeviceQueueFamilyProperties(phys, &nq, qf);
    uint32_t qfam = 0;
    for (uint32_t i = 0; i < nq; i++)
        if (qf[i].queueFlags & VK_QUEUE_COMPUTE_BIT) { qfam = i; break; }
    float prio = 1.0f;
    VkDeviceQueueCreateInfo qci = {VK_STRUCTURE_TYPE_DEVICE_QUEUE_CREATE_INFO};
    qci.queueFamilyIndex = qfam; qci.queueCount = 1; qci.pQueuePriorities = &prio;
    VkDeviceCreateInfo dci = {VK_STRUCTURE_TYPE_DEVICE_CREATE_INFO};
    dci.queueCreateInfoCount = 1; dci.pQueueCreateInfos = &qci;
    if (vkCreateDevice(phys, &dci, NULL, &dev)) die("device");
    VkQueue queue; vkGetDeviceQueue(dev, qfam, 0, &queue);

    Buffer weights[LAYERS + 1], act, norm, kc[LAYERS], vc[LAYERS], cosb, sinb;
    for (int i = 0; i < LAYERS; i++) make_buffer(7077888 * 2, &weights[i]);
    make_buffer(258 * 768 * 2, &weights[LAYERS]);
    make_buffer(ACT_FLOATS * 4, &act);
    make_buffer(43776 * 4, &norm);
    for (int i = 0; i < LAYERS; i++) {
        make_buffer(6 * CAP * 128 * 4, &kc[i]);
        make_buffer(6 * CAP * 128 * 4, &vc[i]);
    }
    make_buffer(CAP * 64 * 4, &cosb);
    make_buffer(CAP * 64 * 4, &sinb);
    {
        char path[1024]; snprintf(path, sizeof(path), "%s/model_weights_fp16.bin", argv[4]);
        FILE *f = fopen(path, "rb"); if (!f) die(path);
        for (int i = 0; i <= LAYERS; i++)
            if (fread(weights[i].mapped, 1, weights[i].size, f) != weights[i].size)
                die("weights short read");
        fclose(f);
    }
    float *embedding = malloc(258 * 768 * 4);
    read_into(argv[4], "embedding_fp32.bin", embedding, 258 * 768 * 4);
    float *actf = act.mapped;
    for (int pos = 0; pos < prompt_len; pos++)
        memcpy(actf + S_X_ALL + pos * 768, embedding + prompt_ids[pos] * 768, 768 * 4);
    read_into(argv[4], "norms.bin", norm.mapped, norm.size);
    read_into(argv[4], "cos256.bin", cosb.mapped, cosb.size);
    read_into(argv[4], "sin256.bin", sinb.mapped, sinb.size);
    printf("MODEL_BUFFERS_OK\n");

    VkDescriptorSetLayout matvec_dl, elem_dl, attn_dl;
    make_layout(3, 12, &matvec_dl, &matvec_layout);
    make_layout(2, 24, &elem_dl, &elem_layout);
    make_layout(5, 28, &attn_dl, &attn_layout);
    matvec_pipe = make_pipeline(argv[1], matvec_layout);
    elem_pipe = make_pipeline(argv[2], elem_layout);
    attn_pipe = make_pipeline(argv[3], attn_layout);

    VkDescriptorPoolSize dps = {VK_DESCRIPTOR_TYPE_STORAGE_BUFFER, 600};
    VkDescriptorPoolCreateInfo dpci = {VK_STRUCTURE_TYPE_DESCRIPTOR_POOL_CREATE_INFO};
    dpci.maxSets = 160; dpci.poolSizeCount = 1; dpci.pPoolSizes = &dps;
    VkDescriptorPool pool; vkCreateDescriptorPool(dev, &dpci, NULL, &pool);
    VkDescriptorSetLayout layouts[LAYERS * 4 + 1 + 1 + LAYERS];
    VkDescriptorSet sets[LAYERS * 4 + 1 + 1 + LAYERS];
    int li = 0;
    for (int i = 0; i < LAYERS * 4 + 1; i++) layouts[li++] = matvec_dl;
    layouts[li++] = elem_dl;
    for (int i = 0; i < LAYERS; i++) layouts[li++] = attn_dl;
    VkDescriptorSetAllocateInfo dsai = {VK_STRUCTURE_TYPE_DESCRIPTOR_SET_ALLOCATE_INFO};
    dsai.descriptorPool = pool; dsai.descriptorSetCount = li; dsai.pSetLayouts = layouts;
    if (vkAllocateDescriptorSets(dev, &dsai, sets)) die("descriptor sets");
    li = 0;
    for (int i = 0; i < LAYERS * 4 + 1; i++) matvec_sets[i] = sets[li++];
    elem_set = sets[li++];
    for (int i = 0; i < LAYERS; i++) attn_sets[i] = sets[li++];

    int in_off[4] = {S_H, S_ATTN, S_H, S_ACT};
    int out_off[4] = {S_QKV, S_O, S_GATEUP, S_DOWN};
    for (int layer = 0; layer < LAYERS; layer++) {
        for (int kind = 0; kind < 4; kind++) {
            Buffer *bufs[3] = {&weights[layer], &act, &act};
            VkDeviceSize offs[3] = {0, (VkDeviceSize)in_off[kind] * 4,
                                    (VkDeviceSize)out_off[kind] * 4};
            VkDeviceSize ranges[3] = {weights[layer].size, act.size - offs[1],
                                      act.size - offs[2]};
            write_set(matvec_sets[layer * 4 + kind], 3, bufs, offs, ranges);
        }
        Buffer *abufs[5] = {&act, &kc[layer], &vc[layer], &cosb, &sinb};
        VkDeviceSize aoffs[5] = {0, 0, 0, 0, 0};
        VkDeviceSize aranges[5] = {act.size, kc[layer].size, vc[layer].size,
                                   cosb.size, sinb.size};
        write_set(attn_sets[layer], 5, abufs, aoffs, aranges);
    }
    {
        Buffer *bufs[3] = {&weights[LAYERS], &act, &act};
        VkDeviceSize offs[3] = {0, S_H * 4, S_LOGITS * 4};
        VkDeviceSize ranges[3] = {weights[LAYERS].size, act.size - offs[1],
                                  act.size - offs[2]};
        write_set(matvec_sets[LAYERS * 4], 3, bufs, offs, ranges);
        Buffer *ebufs[2] = {&act, &norm};
        VkDeviceSize eoffs[2] = {0, 0};
        VkDeviceSize eranges[2] = {act.size, norm.size};
        write_set(elem_set, 2, ebufs, eoffs, eranges);
    }
    printf("MODEL_DESCRIPTORS_OK\n");

    VkCommandPoolCreateInfo cpoci = {VK_STRUCTURE_TYPE_COMMAND_POOL_CREATE_INFO};
    cpoci.queueFamilyIndex = qfam;
    VkCommandPool cmdpool; vkCreateCommandPool(dev, &cpoci, NULL, &cmdpool);
    VkCommandBufferAllocateInfo cbai = {VK_STRUCTURE_TYPE_COMMAND_BUFFER_ALLOCATE_INFO};
    cbai.commandPool = cmdpool; cbai.level = VK_COMMAND_BUFFER_LEVEL_PRIMARY;
    cbai.commandBufferCount = 1;
    VkCommandBuffer cmd;
    if (vkAllocateCommandBuffers(dev, &cbai, &cmd)) die("allocate cmd buffer");
    VkFenceCreateInfo fci = {VK_STRUCTURE_TYPE_FENCE_CREATE_INFO};
    VkFence fence; vkCreateFence(dev, &fci, NULL, &fence);
    int task_count = argc > 7 ? argc - 7 : 1;
    for (int task = 0; task < task_count; task++) {
        if (argc > 7) {
            FILE *pf = fopen(argv[7 + task], "rb");
            if (!pf) die(argv[7 + task]);
            prompt_len = (int)fread(prompt_ids, 4, CAP, pf);
            fclose(pf);
        }
        for (int pos = 0; pos < prompt_len; pos++)
            memcpy(actf + S_X_ALL + pos * 768, embedding + prompt_ids[pos] * 768, 768 * 4);
        printf("PGEN_TASK %d PROMPT_LEN %d\n", task, prompt_len);
        fflush(stdout);
        int gen[CAP], gen_count = 0, submitted = 0, executed = 0;
        double task0 = now_ms(), record_ms = 0, prefill_ms = 0;
        for (int pos = 0;; pos++) {
            if (pos >= prompt_len) {
                if (gen_count >= reps || pos >= CAP) break;
                int tok = argmax258(actf + S_LOGITS_ALL + (pos - 1) * 258);
                gen[gen_count++] = tok;
                if (tok == 257) break;
                memcpy(actf + S_X_ALL + pos * 768, embedding + tok * 768, 768 * 4);
                submitted++;
            }
            double record0 = now_ms();
            vkResetCommandBuffer(cmd, 0);
            VkCommandBufferBeginInfo cbbi = {VK_STRUCTURE_TYPE_COMMAND_BUFFER_BEGIN_INFO};
            if (vkBeginCommandBuffer(cmd, &cbbi)) die("begin cmd");
            dispatch_elem(cmd, 3, 768, S_X_ALL + pos * 768, 0, S_X, 0);
            for (int layer = 0; layer < LAYERS; layer++) {
                dispatch_elem(cmd, 0, 768, S_X, 0, S_H, layer * 1536);
                dispatch_matvec(cmd, layer * 4 + 0, 2304, 768, 0);
                dispatch_attn(cmd, layer, 0, pos);
                dispatch_attn(cmd, layer, 1, pos);
                dispatch_matvec(cmd, layer * 4 + 1, 768, 768, 1769472);
                dispatch_elem(cmd, 1, 768, S_X, S_O, S_X1, 0);
                dispatch_elem(cmd, 0, 768, S_X1, 0, S_H, layer * 1536 + 768);
                dispatch_matvec(cmd, layer * 4 + 2, 4096, 768, 2359296);
                dispatch_elem(cmd, 2, 2048, S_GATE, S_UP, S_ACT, 0);
                dispatch_matvec(cmd, layer * 4 + 3, 768, 2048, 5505024);
                dispatch_elem(cmd, 1, 768, S_X1, S_DOWN, S_X, 0);
            }
            dispatch_elem(cmd, 0, 768, S_X, 0, S_H, LAYERS * 1536);
            dispatch_matvec(cmd, LAYERS * 4, 258, 768, 0);
            dispatch_elem(cmd, 3, 258, S_LOGITS, 0, S_LOGITS_ALL + pos * 258, 0);
            if (vkEndCommandBuffer(cmd)) die("end cmd");
            record_ms += now_ms() - record0;
            VkSubmitInfo submit = {VK_STRUCTURE_TYPE_SUBMIT_INFO};
            submit.commandBufferCount = 1; submit.pCommandBuffers = &cmd;
            vkResetFences(dev, 1, &fence);
            vkQueueSubmit(queue, 1, &submit, fence);
            vkWaitForFences(dev, 1, &fence, VK_TRUE, UINT64_MAX);
            executed++;
            if (pos == prompt_len - 1) prefill_ms = now_ms() - task0;
        }
        double total_ms = now_ms() - task0;
        printf("PGEN_TASK_TIME task=%d executed=%d generated=%d submitted=%d total_ms=%.3f prefill_ms=%.3f record_ms=%.3f ms_per_executed=%.3f\n",
               task, executed, gen_count, submitted, total_ms, prefill_ms,
               record_ms, executed ? total_ms / executed : 0.0);
        printf("PGEN_IDS [");
        for (int i = 0; i < gen_count; i++) printf("%s%d", i ? ", " : "", gen[i]);
        printf("]\nPGEN_TEXT_ESCAPED ");
        for (int i = 0; i < gen_count; i++) {
            int t = gen[i];
            if (t == 10) printf("\\n");
            else if (t >= 32 && t < 127) putchar(t);
            else printf("<%d>", t);
        }
        printf("\n");
        fflush(stdout);
    }
    fflush(stdout);
    if (vkDeviceWaitIdle(dev)) die("device wait idle");
    vkDestroyFence(dev, fence, NULL);
    vkDestroyCommandPool(dev, cmdpool, NULL);
    vkDestroyDescriptorPool(dev, pool, NULL);
    vkDestroyPipeline(dev, attn_pipe, NULL);
    vkDestroyPipeline(dev, elem_pipe, NULL);
    vkDestroyPipeline(dev, matvec_pipe, NULL);
    vkDestroyPipelineLayout(dev, attn_layout, NULL);
    vkDestroyPipelineLayout(dev, elem_layout, NULL);
    vkDestroyPipelineLayout(dev, matvec_layout, NULL);
    vkDestroyDescriptorSetLayout(dev, attn_dl, NULL);
    vkDestroyDescriptorSetLayout(dev, elem_dl, NULL);
    vkDestroyDescriptorSetLayout(dev, matvec_dl, NULL);
    destroy_buffer(&sinb);
    destroy_buffer(&cosb);
    for (int i = LAYERS - 1; i >= 0; i--) { destroy_buffer(&vc[i]); destroy_buffer(&kc[i]); }
    destroy_buffer(&norm);
    destroy_buffer(&act);
    for (int i = LAYERS; i >= 0; i--) destroy_buffer(&weights[i]);
    free(embedding);
    free(qf);
    free(devs);
    vkDestroyDevice(dev, NULL);
    vkDestroyInstance(inst, NULL);
    printf("PGEN_CLEANUP_OK\n");
    fflush(stdout);
    return 0;
}
