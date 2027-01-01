#!/usr/bin/env python3
"""
ZYRQUEN Vulkan GPU matmul backend for phone trunk-cache building.

Measured on Mali-G52 MC2 in Termux (2026-12-31):
  register-blocked 64x64 FP32 matmul: 11.52 / 11.78 GFLOPS
  vec4 FP32 matvec:                    6.43 / 7.21 GB/s
  NumPy CPU trunk cache reference:     ~4 GFLOPS

Scope of v1: only the large linear layers (q/k/v/o/gate/up/down) run on
GPU. RMSNorm, RoPE, attention, SiLU and residuals stay in NumPy. Weights
for frozen trunk layers are transposed once and uploaded into host-visible
coherent Vulkan buffers (UMA, no PCIe-style copies). Activations are
copied through mapped buffers per matmul; the fence wait makes each call
synchronous and easy to verify against the CPU trunk.

Self-test (verify 2 layers against CPU, then bench batch16 x seq110):
  python3 scripts/zyrquen_gpu_backend.py
  python3 scripts/zyrquen_gpu_backend.py --layers 27 --no-cpu-bench
"""

from __future__ import annotations

import argparse
import ctypes
import hashlib
import json
import math
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import zyrquen_runtime as zr  # noqa: E402  (sets thread env before numpy)
import numpy as np  # noqa: E402

LINEAR_KEYS = ("qkv", "o", "gate_up", "down")


def _fused_weight(model: zr.ZyrquenModel, layer: int, key: str) -> np.ndarray:
    """Return the (out, in) weight for a possibly fused linear."""
    w = model.weights[layer]
    if key == "qkv":
        return np.concatenate([w["q"], w["k"], w["v"]], axis=0)
    if key == "gate_up":
        return np.concatenate([w["gate"], w["up"]], axis=0)
    return w[key]

MATMUL_RB_GLSL = r"""
#version 450
layout(local_size_x = 16, local_size_y = 16) in;
layout(set = 0, binding = 0) readonly buffer ABuf { float A[]; };
layout(set = 0, binding = 1) readonly buffer BBuf { float B[]; };
layout(set = 0, binding = 2) writeonly buffer CBuf { float C[]; };
layout(push_constant) uniform Push { uint M; uint N; uint K; } pc;

// 64x64 output tile, each thread owns a 4x4 register block.
shared float As[64][17];
shared float Bs[16][65];

void main() {
    uint lx = gl_LocalInvocationID.x;
    uint ly = gl_LocalInvocationID.y;
    uint tid = ly * 16u + lx;
    uint block_row = gl_WorkGroupID.y * 64u;
    uint block_col = gl_WorkGroupID.x * 64u;
    float acc00 = 0.0, acc01 = 0.0, acc02 = 0.0, acc03 = 0.0;
    float acc10 = 0.0, acc11 = 0.0, acc12 = 0.0, acc13 = 0.0;
    float acc20 = 0.0, acc21 = 0.0, acc22 = 0.0, acc23 = 0.0;
    float acc30 = 0.0, acc31 = 0.0, acc32 = 0.0, acc33 = 0.0;
    for (uint tile = 0u; tile < pc.K; tile += 16u) {
        for (uint i = 0u; i < 4u; ++i) {
            uint idx = tid + i * 256u;
            uint r = idx / 16u;
            uint c = idx % 16u;
            uint grow = block_row + r;
            As[r][c] = (grow < pc.M && tile + c < pc.K)
                ? A[grow * pc.K + tile + c] : 0.0;
            uint br = idx / 64u;
            uint bc = idx % 64u;
            uint gcol = block_col + bc;
            Bs[br][bc] = (tile + br < pc.K && gcol < pc.N)
                ? B[(tile + br) * pc.N + gcol] : 0.0;
        }
        barrier();
        for (uint kk = 0u; kk < 16u; ++kk) {
            float a0 = As[ly * 4u + 0u][kk];
            float a1 = As[ly * 4u + 1u][kk];
            float a2 = As[ly * 4u + 2u][kk];
            float a3 = As[ly * 4u + 3u][kk];
            float b0 = Bs[kk][lx * 4u + 0u];
            float b1 = Bs[kk][lx * 4u + 1u];
            float b2 = Bs[kk][lx * 4u + 2u];
            float b3 = Bs[kk][lx * 4u + 3u];
            acc00 += a0 * b0; acc01 += a0 * b1;
            acc02 += a0 * b2; acc03 += a0 * b3;
            acc10 += a1 * b0; acc11 += a1 * b1;
            acc12 += a1 * b2; acc13 += a1 * b3;
            acc20 += a2 * b0; acc21 += a2 * b1;
            acc22 += a2 * b2; acc23 += a2 * b3;
            acc30 += a3 * b0; acc31 += a3 * b1;
            acc32 += a3 * b2; acc33 += a3 * b3;
        }
        barrier();
    }
    uint row = block_row + ly * 4u;
    uint col = block_col + lx * 4u;
    if (row + 0u < pc.M && col + 0u < pc.N) C[(row + 0u) * pc.N + col + 0u] = acc00;
    if (row + 0u < pc.M && col + 1u < pc.N) C[(row + 0u) * pc.N + col + 1u] = acc01;
    if (row + 0u < pc.M && col + 2u < pc.N) C[(row + 0u) * pc.N + col + 2u] = acc02;
    if (row + 0u < pc.M && col + 3u < pc.N) C[(row + 0u) * pc.N + col + 3u] = acc03;
    if (row + 1u < pc.M && col + 0u < pc.N) C[(row + 1u) * pc.N + col + 0u] = acc10;
    if (row + 1u < pc.M && col + 1u < pc.N) C[(row + 1u) * pc.N + col + 1u] = acc11;
    if (row + 1u < pc.M && col + 2u < pc.N) C[(row + 1u) * pc.N + col + 2u] = acc12;
    if (row + 1u < pc.M && col + 3u < pc.N) C[(row + 1u) * pc.N + col + 3u] = acc13;
    if (row + 2u < pc.M && col + 0u < pc.N) C[(row + 2u) * pc.N + col + 0u] = acc20;
    if (row + 2u < pc.M && col + 1u < pc.N) C[(row + 2u) * pc.N + col + 1u] = acc21;
    if (row + 2u < pc.M && col + 2u < pc.N) C[(row + 2u) * pc.N + col + 2u] = acc22;
    if (row + 2u < pc.M && col + 3u < pc.N) C[(row + 2u) * pc.N + col + 3u] = acc23;
    if (row + 3u < pc.M && col + 0u < pc.N) C[(row + 3u) * pc.N + col + 0u] = acc30;
    if (row + 3u < pc.M && col + 1u < pc.N) C[(row + 3u) * pc.N + col + 1u] = acc31;
    if (row + 3u < pc.M && col + 2u < pc.N) C[(row + 3u) * pc.N + col + 2u] = acc32;
    if (row + 3u < pc.M && col + 3u < pc.N) C[(row + 3u) * pc.N + col + 3u] = acc33;
}
"""

BACKEND_C = r"""
#include <vulkan/vulkan.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

typedef struct {
    VkBuffer buf;
    VkDeviceMemory mem;
    void *ptr;
    VkDeviceSize size;
} Buffer;

typedef struct {
    Buffer buf;
    int k;
    int n;
    int used;
} Weight;

typedef struct { uint32_t m, n, k; } Push;

static VkInstance g_instance;
static VkPhysicalDevice g_phys;
static VkDevice g_device;
static VkQueue g_queue;
static VkCommandPool g_cmd_pool;
static VkDescriptorSetLayout g_set_layout;
static VkDescriptorPool g_desc_pool;
static VkDescriptorSet g_set;
static VkPipeline g_pipeline;
static VkPipelineLayout g_layout;
static Weight *g_weights;
static int g_weight_cap;
static Buffer g_a;
static Buffer g_c;
static char g_error[256] = "";

const char *zg_last_error(void) { return g_error; }

static int fail(const char *what, VkResult r) {
    snprintf(g_error, sizeof(g_error), "%s result=%d", what, (int)r);
    return (int)r == 0 ? -1 : (int)r;
}

static uint32_t find_memory_type(uint32_t type_bits,
                                 VkMemoryPropertyFlags flags) {
    VkPhysicalDeviceMemoryProperties props;
    vkGetPhysicalDeviceMemoryProperties(g_phys, &props);
    for (uint32_t i = 0; i < props.memoryTypeCount; ++i) {
        if ((type_bits & (1u << i)) &&
            (props.memoryTypes[i].propertyFlags & flags) == flags) {
            return i;
        }
    }
    return UINT32_MAX;
}

static int create_buffer(VkDeviceSize size, Buffer *out) {
    memset(out, 0, sizeof(*out));
    out->size = size;
    VkBufferCreateInfo ci = {0};
    ci.sType = VK_STRUCTURE_TYPE_BUFFER_CREATE_INFO;
    ci.size = size;
    ci.usage = VK_BUFFER_USAGE_STORAGE_BUFFER_BIT;
    ci.sharingMode = VK_SHARING_MODE_EXCLUSIVE;
    VkResult r = vkCreateBuffer(g_device, &ci, NULL, &out->buf);
    if (r != VK_SUCCESS) return fail("vkCreateBuffer", r);
    VkMemoryRequirements req;
    vkGetBufferMemoryRequirements(g_device, out->buf, &req);
    VkMemoryPropertyFlags want = VK_MEMORY_PROPERTY_HOST_VISIBLE_BIT |
                                 VK_MEMORY_PROPERTY_HOST_COHERENT_BIT;
    uint32_t type = find_memory_type(
        req.memoryTypeBits, want | VK_MEMORY_PROPERTY_DEVICE_LOCAL_BIT);
    if (type == UINT32_MAX) type = find_memory_type(req.memoryTypeBits, want);
    if (type == UINT32_MAX) {
        snprintf(g_error, sizeof(g_error),
                 "no host-visible coherent memory type");
        return -2;
    }
    VkMemoryAllocateInfo ai = {0};
    ai.sType = VK_STRUCTURE_TYPE_MEMORY_ALLOCATE_INFO;
    ai.allocationSize = req.size;
    ai.memoryTypeIndex = type;
    r = vkAllocateMemory(g_device, &ai, NULL, &out->mem);
    if (r != VK_SUCCESS) return fail("vkAllocateMemory", r);
    r = vkBindBufferMemory(g_device, out->buf, out->mem, 0);
    if (r != VK_SUCCESS) return fail("vkBindBufferMemory", r);
    r = vkMapMemory(g_device, out->mem, 0, size, 0, &out->ptr);
    if (r != VK_SUCCESS) return fail("vkMapMemory", r);
    return 0;
}

static void destroy_buffer(Buffer *b) {
    if (!g_device) { memset(b, 0, sizeof(*b)); return; }
    if (b->ptr) vkUnmapMemory(g_device, b->mem);
    if (b->buf) vkDestroyBuffer(g_device, b->buf, NULL);
    if (b->mem) vkFreeMemory(g_device, b->mem, NULL);
    memset(b, 0, sizeof(*b));
}

static int ensure_buffer(Buffer *b, VkDeviceSize size) {
    if (b->buf && b->size >= size) return 0;
    destroy_buffer(b);
    return create_buffer(size, b);
}

int zg_init(const char *spv_path, char *device_name, int name_cap) {
    if (g_device) return 0;
    VkApplicationInfo app = {0};
    app.sType = VK_STRUCTURE_TYPE_APPLICATION_INFO;
    app.pApplicationName = "zyrquen_gpu_backend";
    app.apiVersion = VK_API_VERSION_1_0;
    VkInstanceCreateInfo ici = {0};
    ici.sType = VK_STRUCTURE_TYPE_INSTANCE_CREATE_INFO;
    ici.pApplicationInfo = &app;
    VkResult r = vkCreateInstance(&ici, NULL, &g_instance);
    if (r != VK_SUCCESS) return fail("vkCreateInstance", r);

    uint32_t dev_count = 0;
    r = vkEnumeratePhysicalDevices(g_instance, &dev_count, NULL);
    if (r != VK_SUCCESS) return fail("vkEnumeratePhysicalDevices", r);
    if (dev_count == 0) {
        snprintf(g_error, sizeof(g_error), "no Vulkan physical device");
        return -3;
    }
    VkPhysicalDevice *devs =
        (VkPhysicalDevice *)malloc(sizeof(VkPhysicalDevice) * dev_count);
    r = vkEnumeratePhysicalDevices(g_instance, &dev_count, devs);
    if (r != VK_SUCCESS) { free(devs); return fail("vkEnumeratePhysicalDevices", r); }

    uint32_t queue_family = UINT32_MAX;
    int best_score = -1;
    for (uint32_t d = 0; d < dev_count; ++d) {
        VkPhysicalDeviceProperties props;
        vkGetPhysicalDeviceProperties(devs[d], &props);
        uint32_t qcount = 0;
        vkGetPhysicalDeviceQueueFamilyProperties(devs[d], &qcount, NULL);
        VkQueueFamilyProperties *queues =
            (VkQueueFamilyProperties *)malloc(sizeof(*queues) * qcount);
        vkGetPhysicalDeviceQueueFamilyProperties(devs[d], &qcount, queues);
        for (uint32_t q = 0; q < qcount; ++q) {
            if (queues[q].queueFlags & VK_QUEUE_COMPUTE_BIT) {
                int score = (props.deviceType ==
                                 VK_PHYSICAL_DEVICE_TYPE_INTEGRATED_GPU ||
                             props.deviceType ==
                                 VK_PHYSICAL_DEVICE_TYPE_DISCRETE_GPU) ? 2 : 1;
                if (score > best_score) {
                    best_score = score;
                    g_phys = devs[d];
                    queue_family = q;
                    if (device_name && name_cap > 0) {
                        snprintf(device_name, (size_t)name_cap, "%s",
                                 props.deviceName);
                    }
                }
            }
        }
        free(queues);
    }
    free(devs);
    if (!g_phys || queue_family == UINT32_MAX) {
        snprintf(g_error, sizeof(g_error), "no Vulkan compute queue");
        return -4;
    }

    float priority = 1.0f;
    VkDeviceQueueCreateInfo qci = {0};
    qci.sType = VK_STRUCTURE_TYPE_DEVICE_QUEUE_CREATE_INFO;
    qci.queueFamilyIndex = queue_family;
    qci.queueCount = 1;
    qci.pQueuePriorities = &priority;
    VkDeviceCreateInfo dci = {0};
    dci.sType = VK_STRUCTURE_TYPE_DEVICE_CREATE_INFO;
    dci.queueCreateInfoCount = 1;
    dci.pQueueCreateInfos = &qci;
    r = vkCreateDevice(g_phys, &dci, NULL, &g_device);
    if (r != VK_SUCCESS) return fail("vkCreateDevice", r);
    vkGetDeviceQueue(g_device, queue_family, 0, &g_queue);

    VkCommandPoolCreateInfo cpi = {0};
    cpi.sType = VK_STRUCTURE_TYPE_COMMAND_POOL_CREATE_INFO;
    cpi.queueFamilyIndex = queue_family;
    r = vkCreateCommandPool(g_device, &cpi, NULL, &g_cmd_pool);
    if (r != VK_SUCCESS) return fail("vkCreateCommandPool", r);

    VkDescriptorSetLayoutBinding bindings[3];
    for (int i = 0; i < 3; ++i) {
        memset(&bindings[i], 0, sizeof(bindings[i]));
        bindings[i].binding = (uint32_t)i;
        bindings[i].descriptorType = VK_DESCRIPTOR_TYPE_STORAGE_BUFFER;
        bindings[i].descriptorCount = 1;
        bindings[i].stageFlags = VK_SHADER_STAGE_COMPUTE_BIT;
    }
    VkDescriptorSetLayoutCreateInfo sli = {0};
    sli.sType = VK_STRUCTURE_TYPE_DESCRIPTOR_SET_LAYOUT_CREATE_INFO;
    sli.bindingCount = 3;
    sli.pBindings = bindings;
    r = vkCreateDescriptorSetLayout(g_device, &sli, NULL, &g_set_layout);
    if (r != VK_SUCCESS) return fail("vkCreateDescriptorSetLayout", r);

    VkDescriptorPoolSize pool_size = {VK_DESCRIPTOR_TYPE_STORAGE_BUFFER, 3};
    VkDescriptorPoolCreateInfo dpi = {0};
    dpi.sType = VK_STRUCTURE_TYPE_DESCRIPTOR_POOL_CREATE_INFO;
    dpi.maxSets = 1;
    dpi.poolSizeCount = 1;
    dpi.pPoolSizes = &pool_size;
    r = vkCreateDescriptorPool(g_device, &dpi, NULL, &g_desc_pool);
    if (r != VK_SUCCESS) return fail("vkCreateDescriptorPool", r);

    VkDescriptorSetAllocateInfo dai = {0};
    dai.sType = VK_STRUCTURE_TYPE_DESCRIPTOR_SET_ALLOCATE_INFO;
    dai.descriptorPool = g_desc_pool;
    dai.descriptorSetCount = 1;
    dai.pSetLayouts = &g_set_layout;
    r = vkAllocateDescriptorSets(g_device, &dai, &g_set);
    if (r != VK_SUCCESS) return fail("vkAllocateDescriptorSets", r);

    FILE *f = fopen(spv_path, "rb");
    if (!f) {
        snprintf(g_error, sizeof(g_error), "cannot open shader %s", spv_path);
        return -5;
    }
    fseek(f, 0, SEEK_END);
    long code_size = ftell(f);
    fseek(f, 0, SEEK_SET);
    uint32_t *code = (uint32_t *)malloc((size_t)code_size);
    if (fread(code, 1, (size_t)code_size, f) != (size_t)code_size) {
        fclose(f); free(code);
        snprintf(g_error, sizeof(g_error), "short shader read %s", spv_path);
        return -6;
    }
    fclose(f);
    VkShaderModuleCreateInfo sm = {0};
    sm.sType = VK_STRUCTURE_TYPE_SHADER_MODULE_CREATE_INFO;
    sm.codeSize = (size_t)code_size;
    sm.pCode = code;
    VkShaderModule module;
    r = vkCreateShaderModule(g_device, &sm, NULL, &module);
    free(code);
    if (r != VK_SUCCESS) return fail("vkCreateShaderModule", r);

    VkPushConstantRange range = {0};
    range.stageFlags = VK_SHADER_STAGE_COMPUTE_BIT;
    range.size = sizeof(Push);
    VkPipelineLayoutCreateInfo li = {0};
    li.sType = VK_STRUCTURE_TYPE_PIPELINE_LAYOUT_CREATE_INFO;
    li.setLayoutCount = 1;
    li.pSetLayouts = &g_set_layout;
    li.pushConstantRangeCount = 1;
    li.pPushConstantRanges = &range;
    r = vkCreatePipelineLayout(g_device, &li, NULL, &g_layout);
    if (r != VK_SUCCESS) return fail("vkCreatePipelineLayout", r);

    VkComputePipelineCreateInfo ci = {0};
    ci.sType = VK_STRUCTURE_TYPE_COMPUTE_PIPELINE_CREATE_INFO;
    ci.stage.sType = VK_STRUCTURE_TYPE_PIPELINE_SHADER_STAGE_CREATE_INFO;
    ci.stage.stage = VK_SHADER_STAGE_COMPUTE_BIT;
    ci.stage.module = module;
    ci.stage.pName = "main";
    ci.layout = g_layout;
    r = vkCreateComputePipelines(g_device, VK_NULL_HANDLE, 1, &ci, NULL,
                                 &g_pipeline);
    vkDestroyShaderModule(g_device, module, NULL);
    if (r != VK_SUCCESS) return fail("vkCreateComputePipelines", r);
    return 0;
}

int zg_upload_weight(int id, const float *transposed, int k, int n) {
    if (!g_device || id < 0 || k <= 0 || n <= 0) {
        snprintf(g_error, sizeof(g_error), "bad upload args");
        return -7;
    }
    if (id >= g_weight_cap) {
        int new_cap = id + 16;
        Weight *next = (Weight *)realloc(g_weights,
                                         sizeof(Weight) * (size_t)new_cap);
        if (!next) {
            snprintf(g_error, sizeof(g_error), "weight table realloc failed");
            return -8;
        }
        memset(next + g_weight_cap, 0,
               sizeof(Weight) * (size_t)(new_cap - g_weight_cap));
        g_weights = next;
        g_weight_cap = new_cap;
    }
    Weight *w = &g_weights[id];
    destroy_buffer(&w->buf);
    int rc = create_buffer((VkDeviceSize)k * (VkDeviceSize)n * 4u, &w->buf);
    if (rc != 0) return rc;
    memcpy(w->buf.ptr, transposed, (size_t)k * (size_t)n * 4u);
    w->k = k;
    w->n = n;
    w->used = 1;
    return 0;
}

int zg_matmul(int id, const float *a, int m, float *out) {
    if (!g_device || id < 0 || id >= g_weight_cap || !g_weights[id].used ||
        m <= 0) {
        snprintf(g_error, sizeof(g_error), "bad matmul args id=%d m=%d", id, m);
        return -9;
    }
    Weight *w = &g_weights[id];
    int rc = ensure_buffer(&g_a, (VkDeviceSize)m * (VkDeviceSize)w->k * 4u);
    if (rc != 0) return rc;
    rc = ensure_buffer(&g_c, (VkDeviceSize)m * (VkDeviceSize)w->n * 4u);
    if (rc != 0) return rc;
    memcpy(g_a.ptr, a, (size_t)m * (size_t)w->k * 4u);

    Buffer *bufs[3] = {&g_a, &w->buf, &g_c};
    VkDescriptorBufferInfo infos[3];
    VkWriteDescriptorSet writes[3];
    for (int i = 0; i < 3; ++i) {
        infos[i].buffer = bufs[i]->buf;
        infos[i].offset = 0;
        infos[i].range = bufs[i]->size;
        memset(&writes[i], 0, sizeof(writes[i]));
        writes[i].sType = VK_STRUCTURE_TYPE_WRITE_DESCRIPTOR_SET;
        writes[i].dstSet = g_set;
        writes[i].dstBinding = (uint32_t)i;
        writes[i].descriptorCount = 1;
        writes[i].descriptorType = VK_DESCRIPTOR_TYPE_STORAGE_BUFFER;
        writes[i].pBufferInfo = &infos[i];
    }
    vkUpdateDescriptorSets(g_device, 3, writes, 0, NULL);

    VkCommandBuffer cmd;
    VkCommandBufferAllocateInfo ai = {0};
    ai.sType = VK_STRUCTURE_TYPE_COMMAND_BUFFER_ALLOCATE_INFO;
    ai.commandPool = g_cmd_pool;
    ai.level = VK_COMMAND_BUFFER_LEVEL_PRIMARY;
    ai.commandBufferCount = 1;
    VkResult r = vkAllocateCommandBuffers(g_device, &ai, &cmd);
    if (r != VK_SUCCESS) return fail("vkAllocateCommandBuffers", r);
    VkCommandBufferBeginInfo bi = {0};
    bi.sType = VK_STRUCTURE_TYPE_COMMAND_BUFFER_BEGIN_INFO;
    bi.flags = VK_COMMAND_BUFFER_USAGE_ONE_TIME_SUBMIT_BIT;
    r = vkBeginCommandBuffer(cmd, &bi);
    if (r != VK_SUCCESS) return fail("vkBeginCommandBuffer", r);
    vkCmdBindPipeline(cmd, VK_PIPELINE_BIND_POINT_COMPUTE, g_pipeline);
    vkCmdBindDescriptorSets(cmd, VK_PIPELINE_BIND_POINT_COMPUTE, g_layout, 0,
                            1, &g_set, 0, NULL);
    Push push = {(uint32_t)m, (uint32_t)w->n, (uint32_t)w->k};
    vkCmdPushConstants(cmd, g_layout, VK_SHADER_STAGE_COMPUTE_BIT, 0,
                       sizeof(push), &push);
    vkCmdDispatch(cmd, (uint32_t)((w->n + 63) / 64),
                  (uint32_t)((m + 63) / 64), 1);
    r = vkEndCommandBuffer(cmd);
    if (r != VK_SUCCESS) return fail("vkEndCommandBuffer", r);

    VkFence fence;
    VkFenceCreateInfo fi = {0};
    fi.sType = VK_STRUCTURE_TYPE_FENCE_CREATE_INFO;
    r = vkCreateFence(g_device, &fi, NULL, &fence);
    if (r != VK_SUCCESS) return fail("vkCreateFence", r);
    VkSubmitInfo si = {0};
    si.sType = VK_STRUCTURE_TYPE_SUBMIT_INFO;
    si.commandBufferCount = 1;
    si.pCommandBuffers = &cmd;
    r = vkQueueSubmit(g_queue, 1, &si, fence);
    if (r == VK_SUCCESS) {
        r = vkWaitForFences(g_device, 1, &fence, VK_TRUE, UINT64_MAX);
    }
    vkDestroyFence(g_device, fence, NULL);
    vkFreeCommandBuffers(g_device, g_cmd_pool, 1, &cmd);
    if (r != VK_SUCCESS) return fail("vkQueueSubmit/vkWaitForFences", r);
    memcpy(out, g_c.ptr, (size_t)m * (size_t)w->n * 4u);
    return 0;
}

void zg_shutdown(void) {
    if (g_device) vkDeviceWaitIdle(g_device);
    for (int i = 0; i < g_weight_cap; ++i) {
        if (g_weights[i].used) destroy_buffer(&g_weights[i].buf);
    }
    free(g_weights);
    g_weights = NULL;
    g_weight_cap = 0;
    destroy_buffer(&g_a);
    destroy_buffer(&g_c);
    if (g_device) {
        if (g_pipeline) vkDestroyPipeline(g_device, g_pipeline, NULL);
        if (g_layout) vkDestroyPipelineLayout(g_device, g_layout, NULL);
        if (g_desc_pool) vkDestroyDescriptorPool(g_device, g_desc_pool, NULL);
        if (g_set_layout) {
            vkDestroyDescriptorSetLayout(g_device, g_set_layout, NULL);
        }
        if (g_cmd_pool) vkDestroyCommandPool(g_device, g_cmd_pool, NULL);
        vkDestroyDevice(g_device, NULL);
    }
    if (g_instance) vkDestroyInstance(g_instance, NULL);
    g_instance = VK_NULL_HANDLE;
    g_phys = VK_NULL_HANDLE;
    g_device = VK_NULL_HANDLE;
    g_queue = VK_NULL_HANDLE;
    g_cmd_pool = VK_NULL_HANDLE;
    g_set_layout = VK_NULL_HANDLE;
    g_desc_pool = VK_NULL_HANDLE;
    g_set = VK_NULL_HANDLE;
    g_pipeline = VK_NULL_HANDLE;
    g_layout = VK_NULL_HANDLE;
}
"""


def _build_dir() -> Path:
    return Path.home() / "zyrquen_termux" / "gpu_backend"


def _ensure_built() -> tuple[Path, Path]:
    work = _build_dir()
    work.mkdir(parents=True, exist_ok=True)
    lib_path = work / "libzyrquen_gpu.so"
    spv_path = work / "matmul_rb.spv"
    digest = hashlib.sha256(
        (MATMUL_RB_GLSL + "\0" + BACKEND_C).encode("utf-8")).hexdigest()
    stamp_path = work / "build.json"
    if lib_path.is_file() and spv_path.is_file() and stamp_path.is_file():
        try:
            stamp = json.loads(stamp_path.read_text(encoding="utf-8"))
            if stamp.get("sha256") == digest:
                return lib_path, spv_path
        except (OSError, ValueError):
            pass

    (work / "matmul_rb.comp").write_text(MATMUL_RB_GLSL, encoding="utf-8")
    (work / "backend.c").write_text(BACKEND_C, encoding="utf-8")
    glslc = shutil.which("glslc")
    glslang = shutil.which("glslangValidator")
    compiler = (os.environ.get("CC") or shutil.which("clang")
                or shutil.which("cc") or shutil.which("gcc"))
    if (not glslc and not glslang) or not compiler:
        raise RuntimeError(
            "missing GPU build tools, run: pkg install clang vulkan-headers "
            "vulkan-loader-android vulkan-tools shaderc")
    shader_cmd = ([glslc, "-O", "matmul_rb.comp", "-o", "matmul_rb.spv"]
                  if glslc else
                  [glslang, "-V", "matmul_rb.comp", "-o", "matmul_rb.spv"])
    print("+", " ".join(shader_cmd), flush=True)
    subprocess.run(shader_cmd, cwd=str(work), check=True)
    cc_cmd = [compiler, "-O2", "-std=c11", "-fPIC", "-shared", "backend.c",
              "-o", "libzyrquen_gpu.so", "-lvulkan"]
    print("+", " ".join(cc_cmd), flush=True)
    subprocess.run(cc_cmd, cwd=str(work), check=True)
    stamp_path.write_text(json.dumps({"sha256": digest}), encoding="utf-8")
    return lib_path, spv_path


class GpuMatmulBackend:
    """Synchronous Vulkan matmul for frozen trunk linear layers."""

    def __init__(self, model: zr.ZyrquenModel, stop_layer: int):
        if stop_layer < 1 or stop_layer > model.layers:
            raise ValueError(f"stop_layer={stop_layer} outside 1..{model.layers}")
        self.model = model
        self.stop_layer = stop_layer
        lib_path, spv_path = _ensure_built()
        self.lib = ctypes.CDLL(str(lib_path))
        self.lib.zg_last_error.restype = ctypes.c_char_p
        self.lib.zg_init.argtypes = [ctypes.c_char_p, ctypes.c_char_p,
                                     ctypes.c_int]
        self.lib.zg_init.restype = ctypes.c_int
        self.lib.zg_upload_weight.argtypes = [ctypes.c_int, ctypes.c_void_p,
                                              ctypes.c_int, ctypes.c_int]
        self.lib.zg_upload_weight.restype = ctypes.c_int
        self.lib.zg_matmul.argtypes = [ctypes.c_int, ctypes.c_void_p,
                                       ctypes.c_int, ctypes.c_void_p]
        self.lib.zg_matmul.restype = ctypes.c_int
        self.lib.zg_shutdown.argtypes = []
        self.lib.zg_shutdown.restype = None

        name_buf = ctypes.create_string_buffer(128)
        rc = self.lib.zg_init(str(spv_path).encode("utf-8"), name_buf, 128)
        self._check(rc, "zg_init")
        self.device_name = name_buf.value.decode("utf-8", "replace")
        self.weight_ids: dict[tuple[int, str], int] = {}
        self.weight_shapes: dict[tuple[int, str], tuple[int, int]] = {}
        self.uploaded_bytes = 0
        started = time.perf_counter()
        next_id = 0
        for layer in range(stop_layer):
            for key in LINEAR_KEYS:
                weight = _fused_weight(model, layer, key)
                transposed = np.ascontiguousarray(weight.T, dtype=np.float32)
                rc = self.lib.zg_upload_weight(
                    next_id, transposed.ctypes.data, int(weight.shape[1]),
                    int(weight.shape[0]))
                self._check(rc, f"zg_upload_weight layer={layer} key={key}")
                self.weight_ids[(layer, key)] = next_id
                self.weight_shapes[(layer, key)] = (int(weight.shape[0]),
                                                    int(weight.shape[1]))
                self.uploaded_bytes += int(transposed.nbytes)
                next_id += 1
        self.upload_seconds = time.perf_counter() - started
        self.closed = False

    def _check(self, rc: int, what: str) -> None:
        if rc != 0:
            raw = self.lib.zg_last_error()
            detail = raw.decode("utf-8", "replace") if raw else ""
            raise RuntimeError(f"{what} failed rc={rc} {detail}")

    def linear(self, layer: int, key: str, inp: np.ndarray) -> np.ndarray:
        n_out, k_in = self.weight_shapes[(layer, key)]
        flat = np.ascontiguousarray(inp, dtype=np.float32).reshape(-1, k_in)
        out = np.empty((flat.shape[0], n_out), dtype=np.float32)
        if flat.shape[0]:
            rc = self.lib.zg_matmul(self.weight_ids[(layer, key)],
                                    flat.ctypes.data, int(flat.shape[0]),
                                    out.ctypes.data)
            self._check(rc, f"zg_matmul layer={layer} key={key}")
        return out.reshape(inp.shape[:-1] + (n_out,))

    def shutdown(self) -> None:
        if not self.closed:
            self.lib.zg_shutdown()
            self.closed = True

    def __enter__(self) -> "GpuMatmulBackend":
        return self

    def __exit__(self, *exc) -> None:
        self.shutdown()


def trunk_hidden_batch(model: zr.ZyrquenModel,
                       token_lists: list[list[int]],
                       stop_layer: int,
                       backend: GpuMatmulBackend | None = None,
                       profile: dict[str, float] | None = None
                       ) -> list[np.ndarray]:
    """Batched frozen-trunk forward; backend=None is the CPU reference.

    When profile is a dict, per-section seconds accumulate into it:
    lin_qkv/lin_o/lin_gate_up/lin_down, norm, rope_attention, silu.
    """
    batch = len(token_lists)
    lengths = [len(t) for t in token_lists]
    t_max = max(lengths)
    padded = np.zeros((batch, t_max), dtype=np.int64)
    for i, tokens in enumerate(token_lists):
        padded[i, :len(tokens)] = tokens
    positions = np.tile(np.arange(t_max), batch)
    x = model.tok_emb[padded].astype(np.float32, copy=True)
    scale = 1.0 / math.sqrt(model.head_dim)
    add_mask = np.zeros((t_max, t_max), dtype=np.float32)
    add_mask[np.triu_indices(t_max, k=1)] = -np.inf
    rope_cos = rope_sin = None
    if model.rope_style == "interleaved":
        angles = np.outer(np.arange(t_max, dtype=np.float64), model.inv_freq)
        rope_cos = np.cos(angles).astype(np.float32)[None, :, None, :]
        rope_sin = np.sin(angles).astype(np.float32)[None, :, None, :]

    def apply_rope_batch(x_: np.ndarray) -> np.ndarray:
        if rope_cos is None or rope_sin is None:
            return model.apply_rope(
                x_.reshape(batch * t_max, model.heads, model.head_dim),
                positions).reshape(batch, t_max, model.heads, model.head_dim)
        half = model.head_dim // 2
        pairs = x_.reshape(batch, t_max, model.heads, half, 2)
        even = pairs[..., 0]
        odd = pairs[..., 1]
        out = np.empty((batch, t_max, model.heads, model.head_dim),
                       dtype=np.float32)
        out_pairs = out.reshape(batch, t_max, model.heads, half, 2)
        out_pairs[..., 0] = even * rope_cos - odd * rope_sin
        out_pairs[..., 1] = odd * rope_cos + even * rope_sin
        return out

    cpu_weights = {}
    if backend is None:
        for layer in range(stop_layer):
            for key in LINEAR_KEYS:
                cpu_weights[(layer, key)] = _fused_weight(model, layer, key)

    def tick(name: str, started: float) -> None:
        if profile is not None:
            profile[name] = profile.get(name, 0.0) + (
                time.perf_counter() - started)

    def lin(layer: int, key: str, inp: np.ndarray) -> np.ndarray:
        started = time.perf_counter()
        if backend is not None:
            out = backend.linear(layer, key, inp)
        else:
            weight = cpu_weights[(layer, key)]
            flat = inp.reshape(-1, inp.shape[-1]) @ weight.T
            out = flat.reshape(inp.shape[:-1] + (weight.shape[0],))
        tick(f"lin_{key}", started)
        return out

    for layer in range(stop_layer):
        w = model.weights[layer]
        started = time.perf_counter()
        h = model.rms_norm(x, w["norm1"])
        tick("norm", started)
        qkv = lin(layer, "qkv", h)
        d = model.d
        q = qkv[..., :d].reshape(batch, t_max, model.heads, model.head_dim)
        k = qkv[..., d:2 * d].reshape(batch, t_max, model.heads,
                                       model.head_dim)
        v = qkv[..., 2 * d:].reshape(batch, t_max, model.heads,
                                      model.head_dim)
        started = time.perf_counter()
        q = apply_rope_batch(q)
        k = apply_rope_batch(k)
        q_t = q.transpose(0, 2, 1, 3)
        k_t = k.transpose(0, 2, 1, 3)
        v_t = v.transpose(0, 2, 1, 3)
        scores = np.matmul(q_t, k_t.transpose(0, 1, 3, 2))
        scores *= scale
        scores += add_mask
        scores -= scores.max(axis=-1, keepdims=True)
        np.exp(scores, out=scores)
        scores /= scores.sum(axis=-1, keepdims=True)
        context = np.matmul(scores, v_t).transpose(0, 2, 1, 3).reshape(
            batch, t_max, model.d)
        tick("rope_attention", started)
        x = x + lin(layer, "o", context)
        started = time.perf_counter()
        h = model.rms_norm(x, w["norm2"])
        tick("norm", started)
        gate_up = lin(layer, "gate_up", h)
        ff = gate_up.shape[-1] // 2
        gate = gate_up[..., :ff]
        up = gate_up[..., ff:]
        started = time.perf_counter()
        hidden = np.exp(-gate)
        hidden += 1.0
        np.reciprocal(hidden, out=hidden)
        hidden *= gate
        hidden *= up
        tick("silu", started)
        x = x + lin(layer, "down", hidden)
    return [x[i, :lengths[i]].copy() for i in range(batch)]


def _compare(cpu: list[np.ndarray], gpu: list[np.ndarray]) -> tuple[float, float, float]:
    max_abs = 0.0
    mean_abs = 0.0
    count = 0
    dot = 0.0
    norm_cpu = 0.0
    norm_gpu = 0.0
    for a, b in zip(cpu, gpu):
        diff = np.abs(a.astype(np.float64) - b.astype(np.float64))
        max_abs = max(max_abs, float(diff.max(initial=0.0)))
        mean_abs += float(diff.sum())
        count += diff.size
        dot += float(np.sum(a.astype(np.float64) * b.astype(np.float64)))
        norm_cpu += float(np.sum(a.astype(np.float64) ** 2))
        norm_gpu += float(np.sum(b.astype(np.float64) ** 2))
    cosine = dot / math.sqrt(norm_cpu * norm_gpu) if norm_cpu and norm_gpu else 0.0
    return max_abs, mean_abs / max(1, count), cosine


def main() -> int:
    parser = argparse.ArgumentParser(description="ZYRQUEN Vulkan GPU backend test")
    parser.add_argument("--model", help="path to ZYRQUEN_ONE.pt")
    parser.add_argument("--layers", type=int, default=2,
                        help="trunk layers to upload/verify/bench")
    parser.add_argument("--batch", type=int, default=16)
    parser.add_argument("--seq", type=int, default=110)
    parser.add_argument("--no-cpu-bench", action="store_true")
    parser.add_argument("--bench-repeat", type=int, default=2,
                        help="trunk bench repeats, best time wins")
    args = parser.parse_args()

    path = zr.find_checkpoint(args.model)
    model = zr.ZyrquenModel(zr.Checkpoint(path), dict(zr.CONFIG))
    model.set_rope("interleaved", 10000.0)
    print(f"BASE {path} size={path.stat().st_size} read-only mmap")
    layers = max(1, min(args.layers, model.layers - 1))

    prompts = [
        "Write a function add(a, b) that returns a + b.\n"
        "def add(a, b):\n    return a + b",
        "Write a function first_item(xs) that returns the first item "
        "or None if xs is empty.\n"
        "def first_item(xs):\n    return xs[0] if xs else None",
    ]
    token_lists = [[256] + list(p.encode("utf-8")) + [257] for p in prompts]

    with GpuMatmulBackend(model, layers) as backend:
        print(f"GPU_BACKEND device={backend.device_name} layers={layers} "
              f"uploaded_mb={backend.uploaded_bytes / 1e6:.1f} "
              f"upload_s={backend.upload_seconds:.2f}")
        cpu = trunk_hidden_batch(model, token_lists, layers, backend=None)
        gpu = trunk_hidden_batch(model, token_lists, layers, backend=backend)
        max_abs, mean_abs, cosine = _compare(cpu, gpu)
        ok = cosine > 0.9999 and max_abs < 0.05
        print(f"GPU_VERIFY layers={layers} max_abs={max_abs:.6f} "
              f"mean_abs={mean_abs:.6f} cosine={cosine:.8f} "
              f"status={'PASS' if ok else 'FAIL'}")
        if not ok:
            return 2

        rng = np.random.default_rng(20261231)
        bench_tokens = [
            [256] + rng.integers(32, 127, size=max(1, args.seq - 2)).tolist()
            + [257]
            for _ in range(args.batch)
        ]
        gpu_s = math.inf
        profile_gpu: dict[str, float] = {}
        for _ in range(max(1, args.bench_repeat)):
            prof: dict[str, float] = {}
            started = time.perf_counter()
            trunk_hidden_batch(model, bench_tokens, layers, backend=backend,
                               profile=prof)
            elapsed = time.perf_counter() - started
            if elapsed < gpu_s:
                gpu_s = elapsed
                profile_gpu = prof
        per_layer = gpu_s / layers
        full_batch_s = per_layer * (model.layers - 1)
        full_cache_s = full_batch_s * math.ceil(162 / args.batch)
        print(f"GPU_BENCH batch={args.batch} seq={args.seq} layers={layers} "
              f"repeat={args.bench_repeat} "
              f"time={gpu_s:.2f}s per_layer={per_layer:.2f}s "
              f"est_full_batch_s={full_batch_s:.1f} "
              f"est_cache162_s={full_cache_s:.0f}")
        print("PROFILE_GPU " + " ".join(
            f"{name}={value:.2f}s" for name, value in
            sorted(profile_gpu.items(), key=lambda item: -item[1])))
        if not args.no_cpu_bench:
            cpu_s = math.inf
            profile_cpu: dict[str, float] = {}
            for _ in range(max(1, args.bench_repeat)):
                prof = {}
                started = time.perf_counter()
                trunk_hidden_batch(model, bench_tokens, layers, backend=None,
                                   profile=prof)
                elapsed = time.perf_counter() - started
                if elapsed < cpu_s:
                    cpu_s = elapsed
                    profile_cpu = prof
            print(f"CPU_BENCH batch={args.batch} seq={args.seq} "
                  f"layers={layers} repeat={args.bench_repeat} "
                  f"time={cpu_s:.2f}s "
                  f"speedup={cpu_s / gpu_s:.2f}x")
            print("PROFILE_CPU " + " ".join(
                f"{name}={value:.2f}s" for name, value in
                sorted(profile_cpu.items(), key=lambda item: -item[1])))

        rows = args.batch * args.seq
        repeat = 3
        for key in LINEAR_KEYS:
            weight = _fused_weight(model, 0, key)
            n_out, k_in = int(weight.shape[0]), int(weight.shape[1])
            inp = rng.normal(scale=0.1, size=(rows, k_in)).astype(np.float32)
            backend.linear(0, key, inp)
            started = time.perf_counter()
            for _ in range(repeat):
                backend.linear(0, key, inp)
            gpu_lin_s = time.perf_counter() - started
            started = time.perf_counter()
            for _ in range(repeat):
                inp @ weight.T
            cpu_lin_s = time.perf_counter() - started
            gflop = 2.0 * rows * n_out * k_in * repeat / 1e9
            print(f"LINEAR_BENCH {key} M={rows} N={n_out} K={k_in} "
                  f"repeat={repeat} gpu_s={gpu_lin_s:.2f} "
                  f"cpu_s={cpu_lin_s:.2f} "
                  f"gpu_gflops={gflop / gpu_lin_s:.2f} "
                  f"cpu_gflops={gflop / cpu_lin_s:.2f} "
                  f"speedup={cpu_lin_s / gpu_lin_s:.2f}x", flush=True)
    print("GPU_BACKEND_DONE")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
